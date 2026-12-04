"""Plot the measured return and extracted upper-gate activity."""
import csv,json,re
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from analysis_common import read_observation


def render(source, destination):
    dest=Path(destination)
    m=json.loads((dest/"result.json").read_text())
    with (dest/"OV_pulses.csv").open("w",newline="") as fp:
        rows=m["OV_gate_events"]
        keys=list(rows[0])+["width_us"]
        writer=csv.DictWriter(fp,fieldnames=keys)
        writer.writeheader()
        for r in rows:
            writer.writerow(dict(r,width_us=1000*(r["release_ms"]-r["assertion_ms"])))
    raw=read_observation(source,"native")
    raw=raw[raw[:,0]<=m["source_real_end_s"]]
    av=read_observation(source,"averaged")
    t=(.049+raw[:,0]-.04400125)*1000
    ta=(av[:,0]-.00600125)*1000
    fig,ax=plt.subplots(2,1,figsize=(8,5.1),sharex=True,gridspec_kw={"height_ratios":[2.3,1]},constrained_layout=True)
    ax[0].axhspan(11.88,12.12,color="#c8d8d0",alpha=.32,label="±1% recovery band")
    ax[0].plot(t[::20],raw[::20,1],color="#165e76",lw=1.3,label="Switched J2")
    ax[0].plot(ta,av[:,1],color="#b25923",lw=1.25,ls="--",label="Matched averaged J2")
    ax[0].set_ylabel("J2 voltage (V)")
    ax[0].set_ylim(11.92,12.188)
    ax[0].legend(loc="lower center",ncols=3,fontsize=8)
    ax[1].plot(ta,av[:,6],color="#b25923",ls="--",lw=1,label="Averaged detector")
    for k,r in enumerate(rows):
        x1,x2,v=r["assertion_ms"],r["release_ms"],r["gate_peak_V"]
        ax[1].plot([x1,x1,x2,x2],[0,v,v,0],color="#165e76",lw=1.3,label=None if k else "Driven detector, switched J2")
    ax[1].set_ylim(-.5,15)
    ax[1].set_ylabel("OV gate (V)")
    ax[1].set_xlabel("Time after restoration of 5 A (ms)")
    ax[1].legend(loc="upper left",ncols=2,fontsize=8)
    for a in ax:
        a.axvline(t[-1],color="#53565b",ls=":",lw=1)
        a.grid(axis="y",color="#dddddd",linewidth=.5)
        a.set_xlim(6.6,12.2)
    ax[0].text(t[-1]+.045,11.925,"Switched record ends",va="bottom",rotation=90,color="#494c51",fontsize=7)
    fig.suptitle("Upper-clamp activity on the 40 V load return\nFW8 ed334be3f722  ·  5 A, room temperature, 16 kHz optical pole",fontsize=12)
    fig.savefig(dest/"40V_return_clamp.png",dpi=170)
    plt.close(fig)
