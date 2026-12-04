"""Replay 40 ms of switched regulation, then disconnect 5 A for 4 ms and observe 8 ms after restoration."""
import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

from device_model import HERE, anchors, install, load_curves, sample
from matched_load import SHA, element, ic
from settled_pilot import set_dc_initial_conditions, simulate, solve_feedback
from reference_corner import install_reference
from routed_seeds import path_for, verify

sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from run import csvout, measures
sys.path.insert(0,str(HERE.parent/"disturbances"))
from analyze import settling


OPEN=0.04000125
RESTORE=OPEN+0.004
END=RESTORE+0.008


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def instrument(deck, parts, finish=END):
    previous="Bload out s0 I=5\n"
    assert deck.count(previous)==1 and deck.count(".tran 55n 40m 26m 55n uic")==1
    deck=deck.replace(previous,f"Bload out s0 I=(time>{OPEN:.10g} && time<{RESTORE:.10g} ? 1e-9*V(out,s0):5)\n")
    deck=deck.replace(".tran 55n 40m 26m 55n uic",f".tran 55n {finish:.10g} 26m 55n uic")
    # Sense every bridge-side branch together: both high-side devices, snubbers and
    # freewheel diodes. The input capacitor bank remains upstream of the zero-volt probe.
    left=deck.index("Vq1 bus ");right=deck.index("* Primary winding resistance")
    bridge,count=re.subn(r"\bbus\b","fw_bridge_plus",deck[left:right])
    assert count==6
    deck=deck[:left]+"Vfw_bridge bus fw_bridge_plus 0\n"+bridge+deck[right:]
    extra_nodes=["v(guarded)","v(leda)","v(ref5)","v(s0)","i(vref5)","i(vledsense)","i(vfw_bridge)"]
    lines=["let pullup_i=-i(vref5)","let pullup_w=v(ref5)*pullup_i",
           f"let feedback_i=(v(out)-v(leda))/{element(deck,'Rf3'):.12g}",
           "let feedback_w=(v(out)-v(s0))*feedback_i"]
    for metric,vec in (("primary_pullup_a","pullup_i"),("primary_ref5_pullup_w","pullup_w"),
                       ("secondary_rf3_a","feedback_i"),("secondary_rf3_branch_w","feedback_w"),
                       ("secondary_if_a","i(vledsense)")):
        lines.append(f"meas tran {metric} avg {vec} from=39m to=40m")
    assist=[]
    if "secondary_OV_override" in parts:
        extra_nodes.extend(("v(fwovref)","v(fwovdiv)","v(fwovbuf)","v(fwovout)","v(fbk)","v(fwovdrain)"))
        assist+=["(v(out)-v(fwovref))/47000","(v(out)-v(fwovdiv))/38300",
                 "8.5e-6","(v(fwovbuf)-v(fwovout)+abs(v(fwovbuf)-v(fwovout)))/120"]
        lines+=["let ov_sink=(v(fbk)-v(fwovdrain))/"+str(parts["secondary_OV_override"]["limit_ohm"]),
                "meas tran ov_standby_sink_a avg ov_sink from=39m to=40m"]
    if "secondary_UV_override" in parts:
        extra_nodes.extend(("v(fwuvdiv)","v(fwuvbuf)","v(fwuvout)","v(fwuvdrain)"))
        assist+=["(v(out)-v(fwuvdiv))/37400","8.5e-6","(v(fwuvbuf)-v(fwuvout)+abs(v(fwuvbuf)-v(fwuvout)))/120"]
        lines+=["let uv_sink=(v(fwuvdrain)-v(fbk))/"+str(parts["secondary_UV_override"]["limit_ohm"]),
                "meas tran uv_standby_sink_a avg uv_sink from=39m to=40m"]
    if assist:
        lines+=["let assist_i="+"+".join(assist),"let assist_w=(v(out)-v(s0))*assist_i",
                "meas tran secondary_assist_draw_a avg assist_i from=39m to=40m",
                "meas tran secondary_assist_load_w avg assist_w from=39m to=40m"]
    rc_branches=[]
    for i,branch in enumerate(parts.get("VCOMMAND_series_to_AGND",[]),1):
        rc_branches.append((f"vcommand",f"fwcmdcap{i}",float(branch["R_ohm"])))
    for i,branch in enumerate(parts.get("VOUT_series_to_FB_REF",[]),1):
        rc_branches.append(("out",f"fwffcap{i}",float(branch["R_ohm"])))
    for i,(start,end,res) in enumerate(rc_branches,1):
        extra_nodes.extend((f"v({start})",f"v({end})"))
        lines.extend((f"let branch{i}_i=(v({start})-v({end}))/{res:.14g}",
                      f"let branch{i}_w={res:.14g}*branch{i}_i*branch{i}_i",
                      f"meas tran rc{i}_irms rms branch{i}_i from=39m to=40m",
                      f"meas tran rc{i}_w avg branch{i}_w from=39m to=40m"))
    for i in range(1,5):
        extra_nodes.extend((f"v(q{i}d)",f"v(bs{i})"))
        lines.extend((f"let vdsq{i}=v(q{i}d)-v(bs{i})",
                      f"meas tran eng_q{i}_peak_vds max vdsq{i} from=39.9m to=40m"))
    lines.extend(["meas tran before avg v(out) from=39.97125m to=40.00125m",
                  "meas tran precondition_start avg v(out) from=39.45m to=39.55m",
                  "meas tran precondition_end avg v(out) from=39.85m to=39.95m"])
    for label,lo,hi in (("settled",.039,.040),("open",OPEN,RESTORE),("return",RESTORE,finish)):
        for field,mode,signal in (("j2_min","min","v(out)"),("j2_max","max","v(out)"),
                                  ("cmd_min","min","v(vcommand)"),("cmd_max","max","v(vcommand)"),
                                  ("choke_peak","max","i(vprobe)"),("latch_max","max","v(mem)"),
                                  ("guard_max","max","v(guarded)")):
            lines.append(f"meas tran {label}_{field} {mode} {signal} from={lo:.12g} to={hi:.12g}")
    lines+=["let cut-tstart=0.0397995","let cut-tstop=0.0400005","cutout",
            "set wr_singlescale","wrdata bridge_current_adaptive.dat i(vfw_bridge)",
            "setplot tran1","linearize v(out) v(mem) v(vcommand) i(vprobe) v(bus) v(servo)",
            "set wr_singlescale","wrdata event_uniform.dat v(out) v(mem) v(vcommand) i(vprobe) v(bus) v(servo)"]
    assert deck.count("\n.control")==1 and deck.count("\nquit\n.endc\n.end")==1
    deck=deck.replace("\n.control","\n.save "+" ".join(sorted(set(extra_nodes)))+"\n.control")
    return deck.replace("\nquit\n.endc\n.end","\n"+"\n".join(lines)+"\nquit\n.endc\n.end")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--calibration",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--ngspice",type=Path,required=True)
    p.add_argument("--lines",type=int,choices=[40,50,60],nargs="+",default=[50,40,60])
    p.add_argument("--board",type=Path,help="Exact PCB exhibiting this compensation; original power-path seed recorded separately")
    p.add_argument("--seed-dir",type=Path);p.add_argument("--params",type=Path)
    p.add_argument("--after-ms",type=float,default=8.,help="Restored-load observation time. Use 20 ms to catch late re-excursions.")
    p.add_argument("--build-only",action="store_true")
    args=p.parse_args()
    if args.after_ms<8:p.error("Observe the restored load for at least 8 ms")
    finish=RESTORE+args.after_ms*1e-3
    cfg=json.loads(args.calibration.read_text(encoding="utf-8-sig"))
    assert cfg["original_board_sha256"]==SHA and cfg["RF1_ohm"]==38000
    parts=cfg["nominal_components"];rp1=cfg["selected_RP1_ohm"]
    dev=sample(load_curves(),.9,anchors()[.9],25)
    exe=args.ngspice.resolve()
    parent=HERE.parent/"optocoupler/seeds"
    rows=[]
    for volts in args.lines:
        src=path_for(args.seed_dir,"regulated",volts) if args.seed_dir else parent/f"{volts}.cir"
        if args.seed_dir and not args.params:raise ValueError("--seed-dir requires extracted --params")
        out=(args.out/str(volts)).resolve();out.mkdir(parents=True,exist_ok=True)
        for lib in ("spice.rc",".spiceinit"):shutil.copyfile(src.parent/lib,out/lib)
        install_reference(src.parent/"reference.lib",out/"reference.lib")
        base=src.read_text(encoding="latin1")
        actual=verify(base,args.params) if args.params else SHA
        if args.board and actual!=sha(args.board):raise ValueError("PCB SHA differs from seeded electrical extraction")
        assert actual in base and "Ccross15 j1protected" in base and re.search(r"^Rf1 divtop fbref 38000$",base,re.M)
        deck=install(base,dev,16000,parts)
        deck,n=re.subn(r"^(Racc_top out accp )\S+",lambda m:m[1]+f"{rp1:.2f}",deck,flags=re.M)
        assert n==1
        op=solve_feedback(deck,out,exe,ic(base,"Cf2"))
        deck=instrument(set_dc_initial_conditions(deck,dev,op,parts),parts,finish)
        case=out/"case.cir";case.write_text(deck,encoding="latin1")
        sig=sha(case)
        meta=dict(seed_board_sha256=actual,board_sha256=actual if args.params else None,
                  scope="Nominal switched plant; reference Figure 9 25 C, native electrical fixture 27 C",
                  line_V=volts,RF1_ohm=38000,RP1_ohm=rp1,pole_Hz=16000,CTR_anchor=.9,
                  selected_parts=parts,initial_dc=op,source_sha256=sha(src),case_sha256=sig,
                  reference_lib_sha256=sha(out/"reference.lib"),opening_s=OPEN,restoration_s=RESTORE,end_s=finish,
                  pullup_power_reference="Power at 5.1 V controller rail. Convert measured current at actual J7 regulator input for board budget.",
                  secondary_power_reference="J2 power into RF3, LED bypass, TL431 and associated components. Already drawn from the switched plant.")
        (out/"conditions.json").write_text(json.dumps(meta,indent=2))
        if args.build_only:continue
        receipt=out/"result.csv"
        if receipt.exists():
            with receipt.open() as f:prior=next(csv.DictReader(f))
            if prior.get("return_evidence_method") in ("matched_native_replay","reconstructed_state_replay","observed_return_only"):
                sys.path.insert(0,str(HERE.parent/"revised_cases"))
                from warm_equivalence import verify_result
                verify_result(out,prior,actual);rows.append(prior);continue
            if prior.get("evidence_method"):
                sys.path.insert(0,str(HERE.parent/"revised_cases"))
                from warm_equivalence import verify_result
                verify_result(out,prior,actual)
                if float(prior["end_time"])<finish-1e-9:raise ValueError("Equivalent nominal run was truncated")
                rows.append(prior);continue
            if prior["case_sha256"]==sig and float(prior["end_time"])>=finish-1e-9 and prior.get("reference_lib_sha256")==meta["reference_lib_sha256"]:
                rows.append(prior);continue
        print(f"Starting combined {volts} V nominal case",flush=True)
        try:
            log=simulate(exe,out,"case")
        except RuntimeError:
            # Keep completed regulation and removal samples when only the subsequent return failed.
            failed=(out/"case.log").read_text(encoding="latin1")
            end=measures(failed).get("end_time",0)
            if not (re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",failed,re.I)
                    and RESTORE+.001<end<finish and (out/"event_uniform.dat").is_file()
                    and (out/"bridge_current_adaptive.dat").is_file()):
                raise
            replay=HERE.parent/"revised_cases"/("reconstructed_return.py" if volts==40 and end>.0491 else "nominal_return_replay.py")
            scope=["--observed-scope"] if replay.name=="reconstructed_return.py" else []
            subprocess.run([sys.executable,str(replay),"--case",str(out),"--out",str(out/"return_replay"),
                            "--ngspice",str(exe),"--after-ms","13","--publish",*scope],check=True,
                           creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
            with receipt.open() as f:rows.append(next(csv.DictReader(f)))
            continue
        for required in ("mean_j2","ripple_j2","mean_bus","eng_choke_rms","return_latch_max","secondary_rf3_branch_w","primary_ref5_pullup_w"):
            if required not in measures(log):raise RuntimeError(f"Missing native measure: {required}")
        if re.search(r"^Error:|^Error |\.\.\. failed!",log,re.M|re.I):raise RuntimeError(log[-8000:])
        m=measures(log)
        if m["end_time"]<finish-1e-9:raise ValueError("Truncated nominal run")
        tbridge,ibridge=np.loadtxt(out/"bridge_current_adaptive.dat").T
        if tbridge[0]>=.0398 or tbridge[-1]<=.04:raise ValueError("Missing complete bridge-current Fourier window")
        np.savetxt(out/"bridge_current_adaptive.csv",np.column_stack((tbridge,ibridge)),delimiter=",",fmt="%.12g",
                   header="time_s,bridge_input_A",comments="")
        (out/"bridge_current_adaptive.dat").unlink()
        tr=out/"event_uniform.dat"
        a=np.loadtxt(tr);t,v=a[:,:2].T
        recovery=settling(t,v,RESTORE)
        event=a[t>=OPEN-.0004]
        np.savetxt(out/"event_trace.csv",event[::8],delimiter=",",fmt="%.11g",
                   header="time_s,J2_V,latch_V,Vcommand_V,choke_A,bus_V,servo_V",comments="")
        rise=(m["open_j2_max"]-m["before"])*1000
        row=dict(**m,line_V=volts,case_sha256=sig,reference_lib_sha256=meta["reference_lib_sha256"],
                 rise_mV=rise,absolute_peak_V=m["open_j2_max"],full_event_peak_V=max(m["open_j2_max"],m["return_j2_max"]),
                 recovered_ms=recovery,minimum_dwell_us=100.0,
                 drift_mV=1000*(m["precondition_end"]-m["precondition_start"]),
                 rise_pass=rise<=360,absolute_pass=m["open_j2_max"]<=12.36,
                 latch_clear=max(m["settled_latch_max"],m["open_latch_max"],m["return_latch_max"])<2.5)
        csvout(receipt,[row]);rows.append(row)
        tr.unlink()  # The exact case regenerates this full-resolution export. Keep the 440 ns event trace.
        print(volts,row["mean_j2"],row["rise_mV"],row["absolute_peak_V"],row["recovered_ms"],row["latch_clear"],flush=True)
    if rows:csvout(args.out/"combined_regulation_and_load.csv",rows)


if __name__=="__main__":main()
