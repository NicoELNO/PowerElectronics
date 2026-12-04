"""Plot native fast and fast-closed slow return ratios for a named feedback population."""
import argparse
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from phase_band import HERE, read


def main(args):
    p = HERE/"phase_band"/args.population
    wave = read(p/"native_bode.csv")
    bias = read(p/"native_loops_and_bias.csv")
    colors = ("#245784","#AE6317","#168477")
    fig,axes = plt.subplots(2,2,sharex="col",figsize=(10.2,6.8))
    for v,col in zip((40,50,60),colors):
        def nominal(r):
            return (int(r["input_V"]) == v and r["family"] == "nominal" and
                    r["optical_specimen"] == "Fixed device, 25 C")
        series = list(filter(nominal,wave))
        op = next(filter(nominal,bias))
        f = [float(r["Hz"]) for r in series]
        for i,stage in enumerate(("fast","slow")):
            ax0,ax1 = axes[:,i]
            fc = float(op[stage+"_crossover_Hz"])
            pm = float(op[stage+"_PM_deg"])
            mag, = ax0.semilogx(f,[float(r[stage+"_dB"]) for r in series],c=col,lw=1.6,
                              label=f"{v} V   {fc:,.1f} Hz   {pm:.1f}°")
            phase=np.unwrap(np.radians([float(r[stage+"_deg"]) for r in series]))*180/np.pi
            ax1.semilogx(f,phase,c=col,lw=1.6)
            ax0.plot(fc,0,"o",ms=4,color=col)
            ax1.plot(fc,pm-180,"o",ms=4,color=col)
    for i,txt in enumerate(("Fast Type II return ratio","Slow precision return ratio · fast loop closed")):
        axes[0,i].set_title(txt,fontsize=11,loc="left",weight="bold")
        axes[0,i].axhline(0,color="0.35",lw=.8,ls="--")
        axes[0,i].legend(frameon=False,fontsize=8,loc="lower left",title="Input · crossover · phase margin",title_fontsize=8)
        axes[1,i].set_xlabel("Frequency (Hz)")
        start=min(float(r["Hz"]) for r in wave)
        axes[1,i].set_xlim(10 if i==0 else start,10000 if i==0 else 3000)
        for a in axes[:,i]:
            a.grid(True,which="both",alpha=.22)
            a.spines[["top","right"]].set_visible(False)
    axes[0,0].set_ylabel("Return magnitude (dB)")
    axes[1,0].set_ylabel("Return phase (degrees)")
    fig.suptitle("Layout F · isolated feedback at full load",x=.06,ha="left",weight="bold")
    fig.subplots_adjust(left=.085,right=.975,bottom=.15,top=.88,hspace=.27,wspace=.22)
    fig.text(.085,.045,f"{args.revision}  |  J2 5 A, 200 kHz  |  Vishay 4N35 sample at 25 °C, CTR group 0.9",fontsize=8,color=".25")
    for ext in ("png","pdf"):
        fig.savefig(p/("feedback_return_ratios."+ext),dpi=170)
    plt.close(fig)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--population",required=True)
    p.add_argument("--revision",required=True)
    main(p.parse_args())
