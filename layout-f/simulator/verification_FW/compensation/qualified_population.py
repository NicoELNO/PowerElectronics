"""Reproduce the selected small-signal hardware, independent passive extremes and optical bias."""
import argparse
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]


def collect(folder):
    results=[]
    pass_count=0
    for r,c in itertools.product((.99,1.01),(.95,1.05)):
        base=folder/f"r{r:.2f}_c{c:.2f}"
        with (base/"branch_tolerance_bounds.csv").open() as f:
            results.extend(dict(RF7_ratio=r,CF1_ratio=c,**row) for row in csv.DictReader(f))
        with (base/"branch_tolerance_cases.csv").open() as f:
            rows=list(csv.DictReader(f))
        assert len(rows)==19926
        pass_count+=sum(float(row["min_fast_PM_deg"])>=45 and float(row["max_fast_PM_deg"])<=75 for row in rows)
    summary=[];native_endpoints=[]
    for v in ("40","50","60"):
        for side,fn in (("min",min),("max",max)):
            candidates=[r for r in results if r["input_V"]==v and r["endpoint"]==side]
            row=fn(candidates,key=lambda r:float(r[side+"_fast_PM_deg"]))
            native_endpoints.append(row)
            pm=float(row[side+"_fast_PM_deg"])
            summary.append(dict(PM_deg=pm,margin_to_45_or_75_deg=pm-45 if side=="min" else 75-pm,
                                crossover_Hz=row[side+"_crossover_Hz"],optical_curve=row[side+"_optical"],
                                primary_series_RC=row[side+"_primary_series_RC"],
                                source_plant= row["source"],RF7_ratio=row["RF7_ratio"],CF1_ratio=row["CF1_ratio"],
                                endpoint=side,input_V=v,load_A=row["load_A"],oscillator_Hz=row["oscillator_Hz"],
                                CTR_anchor=row["dc_CTR_anchor"],opto_pole_Hz=row["pole_Hz"],case_index=row["case_index"]))
    with (folder/"fully_crossed_phase_bounds.csv").open("w",newline="") as out:
        w=csv.DictWriter(out,summary[0]);w.writeheader();w.writerows(summary)
    with (folder/"branch_tolerance_bounds.csv").open("w",newline="") as out:
        w=csv.DictWriter(out,native_endpoints[0]);w.writeheader();w.writerows(native_endpoints)
    result=dict(plant_component_rows=19926,RF7_CF1_combinations=4,independent_branch_hardware=17,
                optical_returns=15,evaluated_return_ratios=19926*4*17*15,tested_rows=19926*4,
                passed_rows=pass_count,out_of_band_rows=19926*4-pass_count,
                min_fast_deg=min(x["PM_deg"] for x in summary),max_fast_deg=max(x["PM_deg"] for x in summary))
    (folder/"fully_crossed_population.json").write_text(json.dumps(result,indent=2))
    return result


def direct_endpoints(args,base,network,sim,run_root):
    results=[]
    for r4,r5 in itertools.product((.99,1.01),repeat=2):
        run_tag=f"rf4_{r4:.2f}_rf5_{r5:.2f}"
        cmd=[sys.executable,str(HERE/"endpoint_witness.py"),*map(str,network[:5]),
             "--ngspice",str(sim),"--work",str(run_root),"--output",args.population,
             "--j2-dc","12.02","--extra",str(base/"settled_aux_stress.inc"),
             "--collector-corner",str(r4),str(r5),"--tl431",str(args.upper_tl431),"--led-shift",".25","--tag",run_tag]
        subprocess.run(cmd,check=True)
        with (base/(run_tag+".csv")).open() as f:
            results.extend({**r,"RF4_ratio":r4,"RF5_ratio":r5} for r in csv.DictReader(f))
    with (base/"direct_extremes.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,results[0]);w.writeheader();w.writerows(results)
    floor=min(results,key=lambda r:float(r["fast_min_deg"]))
    ceil=max(results,key=lambda r:float(r["fast_max_deg"]))
    (base/"direct_extremes.json").write_text(json.dumps(dict(minimum=floor,maximum=ceil,
              reclosed_return_ratios=len(results)*15),indent=2))
    # Extend the controlling divider polarity to a 100 K temperature interval.
    # These are extra directed sensitivities, separate from the 20.3M full returns.
    controlling=sorted({(row["RF4_ratio"],row["RF5_ratio"]) for row in (floor,ceil)})
    for i,(r4,r5) in enumerate(controlling):
        scale=lambda r:1.0201 if r>1 else .9799
        tag="qualified_temperature_drift"+(f"_{i+1}" if len(controlling)>1 else "")
        command=[sys.executable,str(HERE/"endpoint_witness.py"),*map(str,network[:5]),
                 "--ngspice",str(sim),"--work",str(run_root),"--output",args.population,
                 "--j2-dc","12.02",
                 "--collector-corner",str(scale(r4)),str(scale(r5)),"--tl431",str(args.upper_tl431),
                 "--led-shift",".25","--rf7-tol",".0201","--cf1-tol",".05315","--shelf-resistor-drift",".0101"]
        stress=base/"settled_aux_stress.inc"
        subprocess.run([*command,"--extra",str(stress),"--tag",tag],check=True)
        leak=base/"catalog_max_leakage.inc"
        leak.write_text(stress.read_text()+"\n* Hot TAJ bound at rated voltage. Current supplied through the first physical VCOMMAND shelf.\nIcf3_hot shelf_1 0 18.75u\n")
        for test,source in (("catalog_CF3_zero_leak",stress),("catalog_CF3_high_leak",leak)):
            subprocess.run([*command,"--extra",str(source),"--large-cap-bounds",".25","15",
                 "--tag",test+(f"_{i+1}" if len(controlling)>1 else "")],check=True)


def main(args):
    base=HERE/"phase_band"/args.population
    if args.collect:
        print(collect(base));return
    if not args.ngspice or not args.work:
        raise ValueError("Both --work and --ngspice are required for reproduction.")
    base.mkdir(exist_ok=True,parents=True)
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1")
    def run(script,*params):
        subprocess.run([sys.executable,str(HERE/script),*map(str,params)],env=env,check=True)
    sim=args.ngspice.resolve()
    run_root=args.work.resolve()
    cache=run_root/"plant/complete.json"
    if not cache.is_file():run("plant_cache.py","--work",run_root,"--ngspice",sim,"--params",args.routed)
    bound=json.loads(args.routed.read_text(encoding="utf-8-sig"))
    cached=json.loads(cache.read_text())
    route_digest=hashlib.sha256(args.routed.read_bytes()).hexdigest()
    if cached["board_sha256"]!=bound["board_sha256"] or cached.get("routed_params_sha256")!=route_digest:
        raise ValueError("This work directory contains a different power-board revision. Supply a separate scratch directory.")
    selection=args.selection.resolve()
    result=json.loads(selection.read_text());selection_values=result["nominal_components"]
    if selection_values["RF4_ohm"]!=selection_values["RF5_ohm"]:
        raise ValueError("This qualified native/optical sweep assumes the released symmetric collector divider.")
    network=["--network",selection_values["RF7_ohm"]/1000,selection_values["CF1_F"]*1e9,
             selection_values["RF4_ohm"],selection_values["CF2_F"]*1e12]
    for branch in selection_values["VCOMMAND_series_to_AGND"]:
        network.extend(("--shelf",branch["R_ohm"],branch["C_F"]*1e9))
    if args.endpoints_only:
        collect(base)
        direct_endpoints(args,base,network,sim,run_root)
        return
    cp=selection_values["CP2_F"]*1e9
    rp1=result["selected_RP1_ohm"]
    native_seeds=run_root/"study_sources/injection/layout_e_bypass_selection/system/protected_spice"
    if not (native_seeds/"weak_light_60V_filtered_both.cir").is_file():
        subprocess.run([sys.executable,str(ROOT/"simulation_FW/studies.py"),"injection","--work",str(run_root),
                        "--out",str(run_root/"reference"),"--ngspice",str(sim),"--workers","1",
                        "--params",str(args.routed.resolve())],env=env,check=True)
    retained=base/"power_state_decks";retained.mkdir(exist_ok=True)
    for seed in native_seeds.glob("*.cir"):shutil.copyfile(seed,retained/seed.name)
    supplemental=base/"settled_aux_stress.inc"
    for name,value in (("nominal",2.5),("upper_reference",2.5035966)):
        run("selected_assist.py","--selection",selection,"--out",base/(name+".inc"),"--threshold-shift",0,
            "--precision-reference",value)
    supplemental.write_text((base/"upper_reference.inc").read_text()+
        "\n* Extra worst-case off-state capacitance and leakage (both auxiliary FETs).\n"
        "Cextra_ov fwovdrain 0 75p\nRextra_ov fwovdrain 0 83333\n"
        "Cextra_uv fwuvdrain leda 75p\nRextra_uv fwuvdrain leda 83333\n")
    for r,c in itertools.product((.99,1.01),(.95,1.05)):
        run("branch_tolerance.py",*network,"--ngspice",sim,"--work",run_root,
            "--output",args.population+f"/r{r:.2f}_c{c:.2f}","--all","--j2-dc",12.020,
            "--extra",supplemental,"--lead-corner",r,c,"--tl431",args.upper_tl431,"--led-shift",.25)
    print(collect(base))
    direct_endpoints(args,base,network,sim,run_root)
    for name,j2,delta,lib in (("nominal",12,0,args.nominal_tl431),("upper_reference",12.020,.25,args.upper_tl431)):
        opt=[] if not lib else ["--tl431",lib.resolve()]
        run("operating_response.py",*network,"--ngspice",sim,"--work",run_root/"native",
            "--output",args.population+"/"+name,"--j2-dc",j2,"--extra",base/(name+".inc"),
            "--led-shift",delta,"--switched-bias",HERE.parent/"optical_nonlinearity/390ohm_native_and_switched_bias.csv",
            "--precision-nf",cp,"--seed-dir",native_seeds,"--nominal-pole-hz",16000,"--rp1-ohm",rp1,*opt)
        run("response_figure.py","--population",args.population+"/"+name,
            "--revision",args.revision+" / "+name.replace("_"," "))
    run("precision_variation.py","--work",run_root/"native","--ngspice",sim,"--population",args.population,"--tolerance",.013)
    run("optical_bias.py","--population",args.population,"--board",bound["board_sha256"])
    run("closed_input.py",*network,"--ngspice",sim,"--work",run_root,"--output",args.population+"/closed_input",
        "--extra",base/"nominal.inc","--tl431",args.nominal_tl431,"--routed",args.routed,"--precision-nf",cp)
    run("catalog_sweep.py","--ngspice",sim,"--work",run_root,"--routed",args.routed,
        "--population",args.population,"--tl431",args.upper_tl431)
    run("catalog_native.py","--ngspice",sim,"--work",run_root,"--routed",args.routed,
        "--population",args.population,"--tl431",args.upper_tl431,"--room-tl431",args.nominal_tl431)
    (base/"source_binding.json").write_text(json.dumps(dict(sampled_power_stage=json.loads(cache.read_text()),
        routed_parameter_sha256=route_digest,selected_population=hashlib.sha256(selection.read_bytes()).hexdigest(),
        revision_label=args.revision),indent=2))
    run("compare_original.py","--ngspice",sim,"--native",run_root/"native"/args.population,
        "--criteria",base,"--params",args.routed,"--out",base/"matched_compensation")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect",action="store_true")
    p.add_argument("--endpoints-only",action="store_true")
    p.add_argument("--ngspice",type=Path)
    p.add_argument("--work",type=Path)
    p.add_argument("--population",default="FW7_routed")
    p.add_argument("--selection",type=Path,default=HERE.parent/"optical_nonlinearity/RP1_28k7_11n_delayed_UV/selection_result.json")
    p.add_argument("--nominal-tl431",type=Path,default=HERE.parent/"optical_nonlinearity/RP1_28k7_11n_delayed_UV/reference.lib")
    p.add_argument("--upper-tl431",type=Path,default=HERE.parent/"optical_nonlinearity/pilot_28k7_assist_upper60/reference.lib")
    p.add_argument("--routed",type=Path,default=ROOT/"simulation_FW/routed.json")
    p.add_argument("--revision",default="FW dual window / 28.7 kΩ and 11 nF")
    main(p.parse_args())
