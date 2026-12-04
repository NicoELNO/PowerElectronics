"""Summarize six post-READY startup envelopes and their native switching windows."""
import argparse
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from build_cases import digest
from run import csvout


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--envelope-only",action="store_true",help="Summarize long averaged starts without certifying the latch")
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    rows=[]; windows=[]; keys=set()
    fig,axes=plt.subplots(2,3,figsize=(10,5.5),sharex=True,layout="constrained")
    for j,line in enumerate((40,50,60)):
        for speed,clr in (("fast","#00686e"),("slow","#aa5b32")):
            dest=a.work/"startup"/f"{line}_{speed}"
            data=json.loads((dest/"metrics.json").read_text())
            config=json.loads((dest/"conditions.json").read_text())
            keys.add((config["parent_or_routed_board"],config["calibration_sha256"]))
            init=config["initialization"]
            if digest(dest/"case.cir")!=config["deck_sha256"] or data["tlast"]<init.get("ramp_end_s",.915)-1e-8:
                raise ValueError(f"{dest} no longer matches the recorded run")
            trace=np.loadtxt(dest/"envelope.dat")
            names=json.loads((dest/"channels.json").read_text())
            wave=dict(zip(names,trace.T))
            if len(trace)<1000 or np.any(np.diff(wave["time"])<=0):
                raise ValueError(f"Invalid startup trace {dest}")
            out=dict(input_V=line,soft_start=speed,analysis="post-READY averaged envelope",
                PCB=config["parent_or_routed_board"],case_sha256=config["deck_sha256"],
                RP1_ohm=config["RP1_ohm"],SS_cap_uF=init.get("SS_cap_uF"),t_end_s=data["tlast"],ten_percent_ms=data["at10"]*1000,
                ninety_percent_ms=data["at90"]*1000,J2_peak_V=data["peak"],J2_end_mean_V=data["final"],
                choke_peak_A=data["choke_peak"],bus_end_mean_V=data["busfinal"],
                connector_peak_A_after_READY=data["max_input"],connector_average_A_at_end=data["full_input"])
            if "fwovgate" in wave:
                out["secondary_assist_max_gate_V"]=float(wave["fwovgate"].max())
            if "fwuvgate" in wave:
                out["UV_PMOS_min_VGS_V"]=float((wave["fwuvgate"]-wave["leda"]).min())
            rows.append(out)
            for ax,node in zip(axes[:,j],("out","cu")):
                ax.plot(wave["time"][::15]*1000,wave[node][::15],lw=1.1,color=clr,label=speed)
                ax.grid(alpha=.2)
            if not a.envelope_only:
                for mode in ("original","worst"):
                    switch=a.work/"window"/f"{line}_{speed}_{mode}"
                    cfg=json.loads((switch/"conditions.json").read_text())
                    m=json.loads((switch/"metrics.json").read_text())
                    if cfg["parent_or_routed_board"]!=config["parent_or_routed_board"] or cfg["calibration_sha256"]!=config["calibration_sha256"]:
                        raise ValueError(f"Window revision differs from its ramp: {switch}")
                    if digest(switch/"case.cir")!=cfg["deck_sha256"] or m["last"]<cfg["initialization"].get("observation_end_s",.0008)-1e-8:
                        raise ValueError(f"Incomplete switching window {switch}")
                    windows.append(dict(input_V=line,soft_start=speed,aperture=mode,
                        PCB=cfg["parent_or_routed_board"],case_sha256=cfg["deck_sha256"],
                        window_start_in_ramp_ms=1000*cfg["initialization"]["envelope_time_s"],
                        target_in_ramp_ms=1000*cfg["initialization"]["target_time_s"],
                        native_prehistory_us=1e6*cfg["initialization"].get("history_s",0),
                        latch_max_V=m["event_fault"],trip_margin_mV=1000*m["event_margin"],
                        complete_aperture_margin_mV=1000*m["entire_trip_margin"] if "entire_trip_margin" in m else None,
                        complete_aperture_choke_peak_A=m.get("entire_choke_peak"),
                        max_primary_A=m["event_primary"],max_choke_A=m["event_current"],
                        latch_clear=m["event_fault"]<2.5,positive_trip_margin=m["event_margin"]>0))
        axes[0,j].set_title(f"J1 = {line} V")
        axes[1,j].set_xlabel("Time after SS reaches 1.410 V (ms)")
    if len(keys)!=1:raise ValueError("Mixed board or feedback population in startup summary")
    sha,_=keys.pop()
    axes[0,0].set_ylabel("J2 (V)");axes[1,0].set_ylabel("Mean L1 current (A)")
    axes[0,0].legend(frameon=False,title="Soft start")
    fig.suptitle(f"Layout F · {sha[:10]} · 2.4 Ω load, discharged output, precharged input")
    fig.savefig(a.out/"startup_envelopes.png",dpi=180);plt.close(fig)
    csvout(a.out/"startup_summary.csv",rows)
    if windows:csvout(a.out/"native_startup_windows.csv",windows)


if __name__=="__main__":
    main()
