"""Re-run a selected physical feedback population in the full 40 ms switched plant or native overload fixture."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import csv
import json
import os
import re
import shutil
import subprocess
import sys

from device_model import HERE, anchors, install, load_curves, sample, transient_population
from reference_corner import install_reference
from routed_seeds import path_for, verify
from matched_load import SHA, ic, initialize, element
from settled_pilot import set_dc_initial_conditions, solve_feedback
sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from run import csvout, measures


def timestep_abort(folder):
    log=folder/"run.log"
    return log.is_file() and bool(re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",log.read_text(encoding="latin1"),re.I))


def keep_failed_overload(out,history):
    history.mkdir(parents=True,exist_ok=True)
    for name in ("case.cir","conditions.json","run.log","reference.lib",".spiceinit","spice.rc","fw_fault_native.dat"):
        if (out/name).is_file():
            shutil.copyfile(out/name,history/name)


def tighter_overload(deck):
    default=".tran 0.1u 9m 4.3m 30n uic"
    refined=".option klu\n.tran 0.1u 9m 4.3m 15n uic"
    if deck.count(default)!=1:raise ValueError("Unexpected overload transient schedule")
    new=deck.replace(default,refined)
    if new.replace(refined,default)!=deck:raise ValueError("A physical or stimulus statement changed")
    return new


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--calibration",type=Path,required=True)
    p.add_argument("--group",choices=["regulated","overload","upper_reference","nominal_return"],default="regulated")
    p.add_argument("--lines",type=int,choices=[40,50,60],nargs="+",default=[40,50,60])
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--native",type=Path,help="Override the native seed parent")
    p.add_argument("--seed-dir",type=Path);p.add_argument("--params",type=Path)
    p.add_argument("--cc14-uf",type=float,help="Use this physical soft-start capacitance in the warm protection fixture")
    p.add_argument("--temperature",type=int,choices=[-55,-40,0,25,50,75,100],default=25,
                   help="Optical Figure 9 temperature; the main electronics retain the native fixture settings")
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--build-only",action="store_true")
    p.add_argument("--ngspice",default=os.getenv("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"))
    a=p.parse_args()
    cfg=json.loads(a.calibration.read_text(encoding="utf-8-sig"))
    assert cfg["original_board_sha256"]==SHA
    rp1=cfg["selected_RP1_ohm"];parts=cfg["nominal_components"];served=cfg["solved_servo_V"]
    ctr,pole=(.9,16000) if a.group in ("regulated","nominal_return") else (.4,5000)
    dev=sample(load_curves(),ctr,anchors()[ctr],a.temperature)
    parts=transient_population(parts,upper=a.group in ("upper_reference","overload"))
    if a.seed_dir:
        if not a.params:raise ValueError("--seed-dir requires extracted --params")
        a.native=a.seed_dir/a.group

    def run(line):
        if a.group=="regulated" and a.native is None:
            folder=HERE.parent/"optocoupler/seeds";src=folder/f"{line}.cir"
        elif a.group=="upper_reference" and a.native is None:
            folder=HERE.parent/"disturbances/upper_reference/cases"/str(line);src=folder/"case.cir"
        elif a.group=="nominal_return" and a.native is None:
            folder=HERE.parent/"disturbances/nominal_load_cases"/str(line);src=folder/"case.cir"
        elif a.native:
            folder=a.native/str(line);src=folder/"case.cir"
        else:
            import zipfile
            folder=a.out/"overload_input"/str(line);folder.mkdir(parents=True,exist_ok=True)
            arc=HERE.parents[1]/"simulation_FW/routed_ngspice_decks.zip"
            with zipfile.ZipFile(arc) as pack:
                for name in ("case.cir",".spiceinit","spice.rc","reference.lib"):
                    matches=[path for path in pack.namelist() if path.endswith(f"cases/overload/{line}/{name}")]
                    if len(matches)!=1:raise ValueError(f"{arc} lacks unique {line}/{name}")
                    (folder/name).write_bytes(pack.read(matches[0]))
            src=folder/"case.cir"
        source=src.read_text(encoding="latin1")
        actual=verify(source,a.params) if a.params else SHA
        deck=install(source,dev,pole,parts)
        if a.group in ("upper_reference","nominal_return"):
            assert "20.00125m" in deck and "24.00125m" in deck and "32.00125m" in deck
            if a.group=="upper_reference":assert "2.5035966" in deck and "9997.749675" in deck
        deck,n=re.subn(r"^(Racc_top out accp )\S+",lambda m:m[1]+f"{rp1:.2f}",deck,flags=re.M|re.I)
        assert n==1 and re.search(r"^Rf1 divtop fbref 38000\s*$",deck,re.M)
        assert "Rfw_manufacturer_core fw_lcon_pad1 j1protected 1082" in deck
        assert "Ccross15 j1protected" in deck
        out=a.out/a.group/str(line);out.mkdir(parents=True,exist_ok=True)
        case=out/"case.cir"
        for name in ("spice.rc",".spiceinit"):
            shutil.copyfile(folder/name,out/name)
        install_reference(folder/"reference.lib",out/"reference.lib",upper=a.group in ("upper_reference","overload"))
        with (HERE.parent/"optocoupler/operating_points.csv").open() as fp:
            target=next(float(r["VCE_V"]) for r in csv.DictReader(fp)
                        if int(r["input_V"])==line and float(r["load_A"])==5 and float(r["DC_CTR_assumption"])==ctr)
        if re.search(r"^Cf2 .*?\bic=",source,re.M|re.I):target=ic(source,"Cf2")
        initial=solve_feedback(deck,out,Path(a.ngspice).resolve(),target)
        deck=set_dc_initial_conditions(deck,dev,initial,parts)
        if a.group=="overload":
            if a.cc14_uf is not None:
                if a.cc14_uf<=0:raise ValueError("CC14 must be positive")
                deck,n=re.subn(r"^(Css ss 0 )\S+",lambda m:m[1]+f"{a.cc14_uf:.12g}u",deck,flags=re.M|re.I)
                if n!=1:raise ValueError("Missing soft-start capacitor")
            deck,n=re.subn(r"^(meas tran block_at [^\n]+)$",
                           r"\1\nmeas tran peak_before_latch max i(vprobe) from=5m to=$&latch_at\n"
                           r"meas tran peak_before_block max i(vprobe) from=5m to=$&block_at",
                           deck,flags=re.M|re.I)
            assert n==1
        # A previous numerical failure may be reused only for the exact generated model.
        prior_cfg=out/"conditions.json"
        same_prior=(case.exists() and case.read_text(encoding="latin1")==deck and prior_cfg.exists()
                    and json.loads(prior_cfg.read_text()).get("simulation_sha256")==
                    hashlib.sha256(case.read_bytes()+(out/"reference.lib").read_bytes()).hexdigest())
        case.write_text(deck,encoding="latin1")
        metadata=dict(original_board_sha256=SHA,board_sha256=actual,line_V=line,group=a.group,RF1_ohm=38000.,RP1_ohm=rp1,
                      CTR_anchor=ctr,pole_Hz=pole,temperature_curve_C=a.temperature,
                      seed_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
                      deck_sha256=hashlib.sha256(case.read_bytes()).hexdigest(),parts=parts,initial=initial)
        metadata["CC14_effective_uF"]=element(deck,"Css")*1e6
        metadata["simulation_sha256"]=hashlib.sha256(case.read_bytes()+(out/"reference.lib").read_bytes()).hexdigest()
        history=out/"numerical_history"/("default_"+metadata["simulation_sha256"])
        if a.group=="overload" and same_prior and timestep_abort(out):
            keep_failed_overload(out,history)
        for use_refined in (False,True):
            if use_refined:
                # The only changed statements request KLU and halve the maximum timestep.
                if a.group!="overload" or not timestep_abort(history):raise RuntimeError("Missing numerical failure record")
                if ((history/"case.cir").read_bytes()!=case.read_bytes() or
                        (history/"reference.lib").read_bytes()!=(out/"reference.lib").read_bytes()):
                    raise ValueError("First-pass circuit or reference differs from the archived numerical failure")
                base_sha=metadata["simulation_sha256"]
                case.write_text(tighter_overload(deck),encoding="latin1")
                metadata["solver_only_retry"]=dict(original_simulation_sha256=base_sha,
                    failed_log_sha256=hashlib.sha256((history/"run.log").read_bytes()).hexdigest(),
                    solver="KLU",previous_max_step_ns=30,maximum_step_ns=15,
                    physical_and_stimulus_statements_unchanged=True)
                metadata["deck_sha256"]=hashlib.sha256(case.read_bytes()).hexdigest()
                metadata["simulation_sha256"]=hashlib.sha256(case.read_bytes()+(out/"reference.lib").read_bytes()).hexdigest()
            elif a.group=="overload" and timestep_abort(history):
                continue
            (out/"conditions.json").write_text(json.dumps(metadata,indent=2))
            if a.build_only:return None
            receipt=out/"result.csv"
            if receipt.exists():
                with receipt.open() as fp:prior=next(csv.DictReader(fp))
                if prior.get("simulation_sha256")==metadata["simulation_sha256"]:
                    print(f"Reused complete {line} V {a.group} case",flush=True);return prior
            log=out/"run.log"
            res=subprocess.run([a.ngspice,"-b","-o","run.log","case.cir"],cwd=out,capture_output=True,
                               creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
            body=log.read_text(encoding="latin1");metrics=measures(body)
            if a.group=="overload" and not use_refined and timestep_abort(out):
                keep_failed_overload(out,history)
                print(f"Retrying {line} V overload using KLU and 15 ns after a native timestep failure",flush=True)
                continue
            if use_refined and "Using KLU as Direct Linear Solver" not in body:raise ValueError("ngspice did not use KLU")
            break
        if res.returncode or re.search(r"aborted|fatal error|doAnalyses:.*timestep",body,re.I):
            raise RuntimeError(f"Native {a.group} {line} V failed: {body[-800:]}")
        if a.group=="regulated" and (metrics.get("end_time",0)<.039999 or "fw_servo_mean" not in metrics):
            raise RuntimeError(f"Truncated {line} V full-duration regulation test.")
        if a.group=="overload":
            if metrics.get("last",0)<.005:raise RuntimeError("Truncated overload")
            for name in ("choke_at_comparator","choke_at_latch","peak_before_latch","peak_before_block",
                         "latch_at","block_at","base_fault"):
                if name not in metrics:raise RuntimeError(f"No native measurement of {name} in overload case")
            metrics["tripped_before_8p50_A"]=metrics["peak_before_latch"]<8.5 and metrics["base_fault"]<2.5
            metrics["inhibited_before_8p50_A"]=metrics["peak_before_block"]<8.5 and metrics["base_fault"]<2.5
        if a.group in ("upper_reference","nominal_return"):
            if metrics.get("last",0)<.032001:raise RuntimeError("Truncated settled load return")
            sys.path.insert(0,str(HERE.parent/"disturbances"))
            from compare_compensation import collect_matched
            outcome=collect_matched(out,out/"disturbance_metrics",line)
            metrics.update(outcome)
        row=dict(line_V=line,RF1_ohm=38000.,RP1_ohm=rp1,deck_sha256=metadata["deck_sha256"],
                 simulation_sha256=metadata["simulation_sha256"],board_sha256=actual,**metrics)
        csvout(out/"result.csv",[row])
        return row
    with ThreadPoolExecutor(a.workers) as pool:
        rows=list(pool.map(run,a.lines))
    if not a.build_only:csvout(a.out/(a.group+"_"+"_".join(map(str,a.lines))+".csv"),rows)


if __name__=="__main__":main()
