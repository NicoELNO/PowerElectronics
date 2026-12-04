"""Plot native load-release and restoration waveforms with their actual routed board and test population."""
from argparse import ArgumentParser
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def load(root, line):
    dest=root/str(line)
    test=json.loads((dest/"conditions.json").read_text())
    with (dest/"result.csv").open() as f:
        result=next(csv.DictReader(f))
    if "opening_s" in test:
        trace=np.genfromtxt(dest/"event_trace.csv",names=True,delimiter=",")
        return (trace["time_s"],trace["J2_V"],trace["latch_V"],test["opening_s"],test["restoration_s"],
                test["board_sha256"],float(result["before"]),float(result["absolute_peak_V"]),
                float(result["return_j2_min"]),result["recovered_ms"],"nominal")
    trace=np.loadtxt(dest/"pilot.dat")
    return (trace[:,0],trace[:,1],trace[:,2],test["opening_ms"]*.001,test["restore_ms"]*.001,
            test["board_sha256"],float(result["before"]),float(result["peak"]),float(result["minimum_return"]),
            result.get("return_recovery_ms",""),"upper reference, weak 4N35")


def plot(root,out,name,lines):
    fig,axes=plt.subplots(len(lines),2,figsize=(10.2,1.9*len(lines)+1.4),squeeze=False,
                          gridspec_kw={"width_ratios":[.85,1.55]},layout="constrained")
    hashes=set();pop=set()
    for (left,right),line in zip(axes,lines,strict=True):
        t,j,l,opened,back,sha,base,peak,minimum,recovered,label=load(root,line)
        hashes.add(sha);pop.add(label)
        x=(t-opened)*1000;y=(t-back)*1000
        mask=(x>=-.15)&(t<back);left.plot(x[mask],j[mask],color="#155c78",lw=1)
        left.axvline(0,color="#626b70",ls=":",lw=.8)
        left.axhline(12.360,color="#964d2b",ls="--",lw=.8)
        left.set_title(f"{line} V input     {base:.3f} V before removal · {peak:.3f} V peak",fontsize=9,loc="left")
        left.set_ylabel("J2 (V)");left.set_xlim(-.15,4)
        mask=y>=-.03
        right.axhspan(11.88,12.12,color="#71a886",alpha=.16,lw=0)
        right.plot(y[mask],j[mask],color="#155c78",lw=1)
        replay_receipt=root/str(line)/"return_replay_receipt.json"
        if replay_receipt.is_file():
            joined=json.loads(replay_receipt.read_text())
            at=(joined["primary_actual_end_s"]-back)*1000
            right.axvline(at,color="#9a5c2e",ls="--",lw=.8,label="Matched replay begins")
            right.legend(frameon=False,fontsize=7,loc="lower right")
        right.axvline(0,color="#626b70",ls=":",lw=.8)
        rec=f"{float(recovered):.2f} ms to ±1%" if recovered else "sustained ±1% settling unconfirmed"
        latched=bool(np.any(l[mask]>=2.5))
        right.set_title(f"{minimum:.3f} V minimum · {rec} · latch {'set' if latched else 'clear'}",
                        fontsize=9,loc="left")
        right.set_xlim(0,max(y));right.ticklabel_format(useOffset=False,axis="y")
        for ax in (left,right):
            ax.grid(axis="y",color="#99a1a5",alpha=.28);ax.spines[["top","right"]].set_visible(False)
    if len(hashes)!=1 or len(pop)!=1:raise RuntimeError("The plotted traces belong to different configurations.")
    fig.suptitle(f"{name} · 5 A disconnected for 4 ms and restored\n"
                 f"{next(iter(pop))} · board {next(iter(hashes))[:12]} · RF1 38 kΩ · RF7 28.7 kΩ · CP2 100 nF",
                 fontsize=11)
    axes[-1,0].set_xlabel("Time from disconnection (ms)")
    axes[-1,1].set_xlabel("Time from restoration (ms)")
    out.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(out,dpi=200);plt.close(fig)


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--name",default="Revised Layout F")
    p.add_argument("--lines",type=int,nargs="+",default=[40,50,60])
    a=p.parse_args()
    plot(a.root,a.out,a.name,a.lines)


if __name__=="__main__":main()
