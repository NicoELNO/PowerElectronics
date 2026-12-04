"""Replay the released and revised compensation on the same nonlinear averaged plant and routed input seeds."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE=Path(__file__).resolve().parent
OPTICAL=HERE.parent/"optical_nonlinearity"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("calibration","params","seed-dir","ngspice","out"):
        parser.add_argument("--"+k,required=True,type=Path)
    parser.add_argument("--score-only",action="store_true",help="Replot the existing matched cases")
    a=parser.parse_args()
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    final=json.loads(a.calibration.read_text(encoding="utf-8-sig"))
    board=json.loads(a.params.read_text(encoding="utf-8-sig"))["board_sha256"]
    original={"RF4_ohm":1000,"RF5_ohm":1000,"RF7_ohm":82000,"CF1_F":8.2e-9,"CF2_F":470e-12,"CP2_F":10e-9}
    fixed={"original_board_sha256":final["original_board_sha256"],"RF1_ohm":final["RF1_ohm"],
           "selected_RP1_ohm":final["selected_RP1_ohm"],"nominal_components":original}
    base=out/"released_population_same_trim.json"
    base.write_text(json.dumps(fixed,indent=2))
    populations=(("released_82k",base),("routed_revision",a.calibration))
    table={}
    for name,pop in populations:
        if not a.score_only:
            subprocess.run([sys.executable,str(OPTICAL/"averaged_load_screen.py"),"--calibration",str(pop),
                            "--params",str(a.params.resolve()),"--seed-dir",str(a.seed_dir.resolve()),
                            "--ngspice",str(a.ngspice.resolve()),"--out",str(out/name),"--after-ms","40"],
                           check=True,creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
        with (out/name/"averaged_screen.csv").open(encoding="utf-8-sig") as file:
            data=list(csv.DictReader(file))
        if len(data)!=6 or any(not r.get("final_t") for r in data):
            raise RuntimeError(f"Incomplete averaged comparison for {name}")
        table[name]={(int(r["line_V"]),r["corner"]):r for r in data}
    rows=[];fig,axes=plt.subplots(3,2,figsize=(10,6.6),sharex=True,layout="constrained")
    for line,pair in zip((40,50,60),axes,strict=True):
        for corner,ax in zip(("nominal","upper_reference"),pair,strict=True):
            row={"routed_power_stage_sha256":board,"input_V":line,"corner":corner}
            calibrations=[]
            for name,color in (("released_82k","#936046"),("routed_revision","#175a78")):
                root=out/name/corner/str(line)
                cond=json.loads((root/"conditions.json").read_text())
                metric=table[name][(line,corner)]
                if cond["board_sha256"]!=board or cond["RP1"]!=final["selected_RP1_ohm"]:
                    raise ValueError(f"{root} differs in copper or trim")
                if name=="released_82k":
                    deck=(root/"averaged.cir").read_text(encoding="latin1")
                    if any(s in deck.lower() for s in ("fwov","fwuv","fwcmdcap","rtranslation","bauxfloor","bcmdfloor")):
                        raise ValueError("Released compensation contains additional shunts or assist devices")
                calibrations.append(metric["calibrated_plant_points"])
                for field in ("before","rise_mV","peak","rmin","recovery_ms","within_360mV","within_12p360V"):
                    row[name+"_"+field]=metric[field]
                wave=np.loadtxt(root/"avg_trace.dat",usecols=(0,1))
                display=wave[::10]
                ax.plot((display[:,0]-.00200125)*1000,display[:,1],lw=.95,color=color,
                        label="Released 82 kΩ" if name=="released_82k" else "Revised 28.7 kΩ + assist")
            if calibrations[0]!=calibrations[1]:
                raise ValueError("Different inner-current plant in matched pair")
            s1,s2=row["released_82k_recovery_ms"],row["routed_revision_recovery_ms"]
            row["revision_minus_released_recovery_ms"]=float(s2)-float(s1) if s1 and s2 else ""
            row["recovery_band_V"]="11.88–12.12";row["minimum_dwell_us"]=100
            row["restored_observation_ms"]=40;row["RF1_ohm"]=final["RF1_ohm"];row["frozen_RP1_ohm"]=final["selected_RP1_ohm"]
            rows.append(row)
            ax.axhspan(11.88,12.12,color="#71a886",alpha=.12,lw=0)
            ax.axvline(4,ls=":",color="#666",lw=.8)
            ax.axhline(12.36,ls="--",color="#a44232",lw=.65)
            ax.set_title(f"{line} V · "+("room sample" if corner=="nominal" else "weak 4N35, high reference"),loc="left",fontsize=9)
            ax.set_ylabel("J2 (V)");ax.grid(axis="y",alpha=.18);ax.spines[["top","right"]].set_visible(False)
    for ax in axes[-1]:ax.set_xlabel("Time from 5 A removal (ms), restored at 4 ms")
    axes[0,0].legend(frameon=False,fontsize=8)
    fig.suptitle(f"Matched averaged response · input stage {board[:12]} · RF1 38 kΩ · RP1 {final['selected_RP1_ohm']/1000:.5f} kΩ\n"
                 "Shading marks the 11.88–12.12 V recovery band. The dashed line marks the 12.360 V ceiling.",fontsize=11)
    fig.savefig(out/"matched_recovery.png",dpi=180);plt.close(fig)
    with (out/"matched_recovery.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.DictWriter(file,rows[0]);w.writeheader();w.writerows(rows)


if __name__=="__main__":
    main()
