"""Reclose all sampled plants with the purchased resistor and temperature-dependent TAJ capacitor bounds."""
import argparse
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
from phase_band import HERE,read,write


def main(args):
    base=HERE/"phase_band"/args.population
    wide=base/"catalog_full";wide.mkdir(exist_ok=True,parents=True)
    declared=json.loads(args.routed.read_text(encoding="utf-8-sig"))
    stamp=json.loads((args.work/"plant/complete.json").read_text())
    assert declared["board_sha256"]==stamp["board_sha256"] and stamp["routed_params_sha256"]==hashlib.sha256(args.routed.read_bytes()).hexdigest()
    bound=read(base/"direct_extremes.csv")
    controlling={(float(r["RF4_ratio"]),float(r["RF5_ratio"])) for r in (
                 min(bound,key=lambda r:float(r["fast_min_deg"])),max(bound,key=lambda r:float(r["fast_max_deg"])))}
    if controlling!={(.99,1.01)}:raise ValueError("Expected the same controlling collector polarity for both directed extrema")
    actual=(1-.00351,1+.00351)
    source=(base/"settled_aux_stress.inc").read_text()
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1")
    limits=[];tested=0;bad=0;per=[]
    for leakage in (0.,18.75):
        aux=wide/f"CF3_leak_{leakage:g}u.inc"
        # No DC path through CF3 appears in the zero-leakage specimen.
        aux.write_text(source+(f"\nIcf3_hot shelf_1 0 {leakage:g}u\n" if leakage else ""))
        for r,c in itertools.product((1-.00351,1+.00351),(1-.05315,1+.05315)):
            tag=f"{args.population}/catalog_full/series_{r:.5f}_{c:.5f}_leak_{leakage:g}"
            out=HERE/"phase_band"/tag
            command=[sys.executable,str(HERE/"branch_tolerance.py"),"--network","28.7","11","1000","470",
                     "--shelf","715","15000","--shelf","475","51","--work",str(args.work.resolve()),
                     "--ngspice",str(args.ngspice.resolve()),"--output",tag,"--all","--j2-dc","12.02",
                     "--extra",str(aux),"--tl431",str(args.tl431.resolve()),"--led-shift",".25",
                     "--lead-corner",str(r),str(c),"--large-cap-tolerance",".25","--large-esr","15",
                     "--branch-r-tolerance",".00351","--collector-corner",*map(str,actual)]
            fingerprint=hashlib.sha256((stamp["routed_params_sha256"]+" ".join(command)+aux.read_text()).encode()).hexdigest()
            receipt=out/"curve_receipt"
            if not receipt.is_file() or receipt.read_text()!=fingerprint:
                subprocess.run(command,env=env,check=True)
                receipt.write_text(fingerprint)
            summaries=read(out/"branch_tolerance_bounds.csv")
            full=read(out/"branch_tolerance_cases.csv")
            assert len(full)==19926
            tested+=len(full)*17*15
            failed=sum(float(p["min_fast_PM_deg"])<45 or float(p["max_fast_PM_deg"])>75 for p in full)
            bad+=failed
            details=dict(RF7_ratio=r,CF1_ratio=c,CF3_leak_uA=leakage,RF4_ratio=actual[0],RF5_ratio=actual[1])
            limits.extend(dict(**details,**p) for p in summaries)
            per.append(dict(**details,return_ratios=len(full)*17*15,rows_outside_45_75=failed))
            write(wide/"completed_blocks.csv",per)
    write(wide/"candidate_limits.csv",limits)
    result=[]
    for v in ("40","50","60"):
        for label,fn in (("min",min),("max",max)):
            t=fn((p for p in limits if p["input_V"]==v and p["endpoint"]==label),key=lambda p:float(p[label+"_fast_PM_deg"]))
            pm=float(t[label+"_fast_PM_deg"])
            result.append(dict(board_sha256=declared["board_sha256"],PM_deg=pm,margin_deg=pm-45 if label=="min" else 75-pm,
                               crossover_Hz=t[label+"_crossover_Hz"],**t))
    write(wide/"catalog_phase_bounds.csv",result)
    summary=dict(board_sha256=declared["board_sha256"],routed_parameter_sha256=stamp["routed_params_sha256"],
                 sampled_power_filter_pairs=19926,compensation_combinations=4,independent_branch_RC_combinations=17,
                 optical_return_ratios=15,CF3_leakage_values_uA=[0,18.75],CF3_tolerance=.25,CF3_ESR_max_sensitivity_ohm=15,
                 collector_population="Same-land 0.1%, 25 ppm/K purchasing choice. More adverse of the individually checked divider polarities.",
                 RF4_and_RF5_ratios=actual,RF7_RF8_RF9_tolerance=.00351,CF1_tolerance=.05315,CF4_tolerance=.05,
                 return_ratios=tested,rows_outside_45_to_75=bad,min_deg=min(r["PM_deg"] for r in result),max_deg=max(r["PM_deg"] for r in result))
    (wide/"catalog_envelope.json").write_text(json.dumps(summary,indent=2));print(summary)


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    q.add_argument("--population",required=True);q.add_argument("--work",required=True,type=Path)
    q.add_argument("--routed",required=True,type=Path);q.add_argument("--ngspice",required=True,type=Path)
    q.add_argument("--tl431",type=Path,default=HERE.parent/"optical_nonlinearity/pilot_28k7_assist_upper60/reference.lib")
    main(q.parse_args())
