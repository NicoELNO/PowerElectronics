"""Verify the high effective REF5025 noise-reduction capacitance against the full slow/fast startup grid."""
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

from build_cases import digest


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("work","board","population","params","calibration","out","ngspice"):
        p.add_argument("--"+k,required=True,type=Path)
    p.add_argument("--cp3-uf",type=float,default=33)
    p.add_argument("--end-s",type=float,default=3)
    p.add_argument("--score-only",action="store_true",help="Replot completed exact native and averaged evidence")
    a=p.parse_args()
    board=digest(a.board)
    installed=json.loads(a.population.read_text())
    if installed["pcb_sha256"]!=board:raise ValueError("Wrong soft-start population")
    root=a.work.resolve();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    def replay(line,speed,tracked=False):
        source=root/"tests"/"startup"/f"{line}_{speed}"
        initial=json.loads((source/"conditions.json").read_text())
        if initial["parent_or_routed_board"]!=board or initial["deck_sha256"]!=digest(source/"case.cir"):
            raise ValueError(f"{line} V {speed} startup source does not match the final board")
        dest=out/f"{line}_{speed}"
        argv=[sys.executable,str(Path(__file__).with_name("startup_cap_trials.py")),"--startup",str(source),
              "--out",str(dest),"--inputs",str(root/"native/inputs"),"--ngspice",str(a.ngspice.resolve()),
              "--calibration",str(a.calibration.resolve()),"--params",str(a.params.resolve()),
              "--ss-uf",str(installed["CC14_uF"][speed]),"--nr-uf",str(a.cp3_uf),"--line",str(line),
              "--speed",speed,"--end-s",str(a.end_s)]
        if tracked:argv.extend(["--native-full","--lead-us","200"])
        if not a.score_only:
            subprocess.run(argv,check=True,creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
        return dest
    rows=[];fig,axes=plt.subplots(2,3,figsize=(10,5.5),sharex=True,layout="constrained")
    for line in (60,40,50):
        col=(line-40)//10
        for speed,color in (("fast","#17657a"),("slow","#a45c29")):
            dest=replay(line,speed)
            e=json.loads((dest/"envelope/metrics.json").read_text())
            s=json.loads((dest/"chronology/chronology.json").read_text())
            w=json.loads((dest/"window/conditions.json").read_text())
            names=json.loads((dest/"envelope/channels.json").read_text())
            t,v,i=np.loadtxt(dest/"envelope/envelope.dat",usecols=(0,names.index("out"),names.index("cu"))).T
            if (t[-1]<a.end_s-1e-5 or s["board"]!=board or w["CP3_effective_uF"]!=a.cp3_uf
                    or w["CSS_effective_uF"]!=installed["CC14_uF"][speed]
                    or s["parent_deck"]!=digest(dest/"window/case.cir")
                    or s["diagnostic_deck"]!=digest(dest/"chronology/case.cir")):
                raise ValueError("Incomplete or different high-NR evidence")
            for ax,y in zip(axes[:,col],(v,i),strict=True):
                ax.plot(t[::20],y[::20],lw=1,color=color,label=speed)
            rows.append(dict(board_sha256=board,input_V=line,soft_start=speed,CP3_effective_uF=a.cp3_uf,
                CC14_effective_uF=installed["CC14_uF"][speed],envelope_duration_s=e["tlast"],
                J2_peak_V=e["peak"],J2_final_V=e["final"],at_90pct_s=e.get("at90"),at_12V_s=e.get("at12"),
                envelope_peak_mean_choke_A=e["choke_peak"],final_bridge_V=e["busfinal"],final_input_A=e["full_input"],
                selected_time_s=w["initialization"]["target_time_s"],switched_window_us=95,
                native_peak_choke_A=s["L1_A_max_before_latch"],peak_guard_V=s["guard_V_max_before_latch"],
                margin_to_885mV_mV=1000*(.885-s["guard_V_max_before_latch"]),latched=s["latched"]))
        axes[0,col].set_title(f"J1 = {line} V")
        axes[1,col].set_xlabel("Time after SS reaches 1.410 V (s)")
    for ax in axes.flat:
        ax.grid(axis="y",alpha=.22)
        ax.spines[["top","right"]].set_visible(False)
    axes[0,0].set_ylabel("J2 (V)");axes[1,0].set_ylabel("Mean L1 current (A)")
    axes[0,0].legend(frameon=False)
    fig.suptitle(f"Layout F · board {board[:12]} · {a.cp3_uf:g} µF effective at REF5025 TRIM/NR\n"
                 f"2.4 Ω load · CC14 {installed['CC14_uF']['fast']:.2f} µF fast / {installed['CC14_uF']['slow']:.2f} µF slow")
    fig.savefig(out/"high_NR_startup.png",dpi=180);plt.close(fig)
    with (out/"high_NR_startup.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.DictWriter(file,rows[0]);w.writeheader();w.writerows(rows)
    worst=max(rows,key=lambda r:r["peak_guard_V"])
    dest=replay(worst["input_V"],worst["soft_start"],tracked=True)
    history=json.loads((dest/"window_full/metrics.json").read_text())
    (out/"limiting_history.json").write_text(json.dumps(dict(worst_initial_window=worst,
        history_us=200,additional_observation_us=800,metrics=history),indent=2))


if __name__=="__main__":main()
