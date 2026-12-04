"""Reclose the released and revised fast feedback on the same extracted power-stage specimen."""
import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from phase_band import crossovers


def original(circuit):
    a,b=circuit.index("\nRpri_0 "),circuit.index("\n.control")
    assist=circuit[a:b]
    for required in ("Rpri_1 ","Rovlimit ","Ruvlimit ","Vaux_precision "):
        if required not in assist:raise ValueError("Unexpected revision of the warm assist circuit")
    base=circuit[:a]+circuit[b:]
    for description,value in (("Rlead comp fbk","82000"),("Cf1 fbref comp","8.2n")):
        base,n=re.subn(r"(?m)^("+re.escape(description)+r" )\S+$",lambda m:m[1]+value,base)
        if n!=1:raise ValueError(description)
    if "Cacc_int " in base or "Vfixedtrim acservo 0" not in base:
        raise ValueError("Use the fast return with the precision servo held at DC")
    return base


def match_trim(circuit,folder,target,ngspice):
    trim=float(re.search(r"(?m)^Vfixedtrim acservo 0 (\S+)",circuit)[1])
    # The non-conducting auxiliary switches still have leakage. Removing them and
    # changing the TL431 branch changes trim slightly at the same J2/current command.
    # Freeze the precision output only after solving this new DC operating point.
    base=circuit.partition("\n.control")[0]
    for step in (.001,.00002):
        half_range=50*step
        probe=base+f"""
.control
set wr_singlescale
set numdgt=13
dc Vfixedtrim {trim-half_range:.15g} {trim+half_range:.15g} {step:.15g}
wrdata dc_trim.dat v(vcommand)
quit
.endc
.end
"""
        (folder/"dc_trim.cir").write_text(probe)
        subprocess.run([str(ngspice.resolve()),"-b","-o","dc_trim.log","dc_trim.cir"],cwd=folder,
                       check=True,stdout=subprocess.DEVNULL)
        trial=np.loadtxt(folder/"dc_trim.dat");x=trial[:,0];error=trial[:,1]-target
        i=np.flatnonzero((error[:-1]>=0)&(error[1:]<=0))
        if len(i)!=1:raise ValueError(f"No unique physically matched precision trim in {folder}")
        k=i[0];trim=x[k]-(x[k+1]-x[k])*error[k]/(error[k+1]-error[k])
    return re.sub(r"(?m)^(Vfixedtrim acservo 0 )\S+",lambda m:m[1]+f"{trim:.14g}",circuit)


def main(args):
    out=args.out.resolve();out.mkdir(exist_ok=True,parents=True)
    route=json.loads(args.params.read_bytes())["board_sha256"]
    binder=json.loads((args.criteria/"source_binding.json").read_bytes())
    if binder["sampled_power_stage"]["board_sha256"]!=route:raise ValueError("Different extracted geometry")
    fig,axes=plt.subplots(2,2,sharex=True,figsize=(8.6,5.1),layout="constrained")
    rows=[]
    for ix,(ref,family,ctr,pole) in enumerate((("nominal","nominal",.9,16000),("upper_reference","weak_rated",.4,5000))):
        for line in (40,50,60):
            folder=args.native/ref/f"{family}_{line}V_filtered_fast"/"25"
            template=(folder/"case.cir").read_text()
            target_command=float(np.loadtxt(folder/"op.dat").ravel()[2])
            measured=[]
            for label,circuit,color in (("released 82k / 8.2n",original(template),"#915334"),
                                        ("routed 28.7k / 11n",template,"#14647a")):
                work=out/f"{ref}_{line}V"/label.split()[0];work.mkdir(exist_ok=True,parents=True)
                for name in (".spiceinit","spice.rc","TL431_vendor.lib"):
                    shutil.copyfile(folder/name,work/name)
                if label.startswith("released"):
                    circuit=match_trim(circuit,work,target_command,args.ngspice)
                (work/"case.cir").write_text(circuit)
                subprocess.run([str(args.ngspice.resolve()),"-b","-o","run.log","case.cir"],cwd=work,
                               check=True,stdout=subprocess.DEVNULL)
                logs=(work/"run.log").read_text(errors="replace")
                if re.search(r"aborted|fatal error|^error:",logs,re.I|re.M):raise ValueError(work)
                x=np.loadtxt(work/"response.dat");op=np.loadtxt(work/"op.dat").ravel()[1:]
                f=x[:,0];h=x[:,1]+1j*x[:,2];cross=crossovers(f,h[None,:]);assert len(cross)==1
                assert f[0]<10 and f[-1]>97500 and abs(op[4]-(12.02 if ix else 12))<.0001
                optic=1/(2*np.pi*1000*float(re.search(r"(?m)^Copto opto 0 (\S+)",circuit)[1]))
                if abs(optic-pole)>1:raise ValueError("Mismatched optical pole")
                pm,fc,_=cross[0]
                rows.append(dict(board_sha256=route,corner=ref,feedback=label,line_V=line,load_A=5,clock_Hz=200000,
                                 optical_room_CTR_anchor=ctr,pole_Hz=pole,fixed_device_temperature_C=25,
                                 fast_cross_Hz=fc,fast_PM_deg=pm,LED_mA=op[0]*1000,VCOMMAND_V=op[1],J2_V=op[4],
                                 held_precision_trim_V=op[5]))
                measured.append(op)
                if line==50:
                    legend="Released · 82 kΩ, 8.2 nF" if label.startswith("released") else "Revised · 28.7 kΩ, 11 nF"
                    for ax,val in zip(axes[:,ix],(20*np.log10(abs(h)),np.rad2deg(np.unwrap(np.angle(h))))):
                        ax.semilogx(f,val,color=color,lw=1.5,label=legend)
                    for ax,val in zip(axes[:,ix],(0,pm-180)):
                        ax.plot(fc,val,"o",ms=5,color=color)
            delta=np.abs(measured[0]-measured[1])
            if delta[1]>.0001 or delta[0]>.01*measured[1][0]:
                raise ValueError(f"Different warm bias at {line} V, {family}: {delta}")
        axes[0,ix].set_title("Room sample · 16 kHz pole" if ix==0 else "Weak sample · high reference · 5 kHz pole",fontsize=10)
        axes[0,ix].axhline(0,color=".55",ls="--",lw=.8)
        axes[0,ix].set_ylim(-35,27);axes[1,ix].set_ylim(-205,-65)
        axes[0,ix].legend(fontsize=8,frameon=False)
        axes[1,ix].set(xlabel="Frequency (Hz)",xlim=(80,10000))
        for ax in axes[:,ix]:
            ax.grid(True,which="both",alpha=.20);ax.spines[["right","top"]].set_visible(False)
    axes[0,0].set_ylabel("Return magnitude (dB)");axes[1,0].set_ylabel("Return phase (degrees)")
    fig.suptitle(f"Layout F · {route[:12]} · 50 V, 5 A, 200 kHz\nFast feedback at the same warm bias · dots mark unity gain",fontsize=11)
    fig.savefig(out/"compensation_comparison.png",dpi=180);plt.close(fig)
    with (out/"compensation_comparison.csv").open("w",newline="") as file:
        writer=csv.DictWriter(file,rows[0]);writer.writeheader();writer.writerows(rows)


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    for name in ("ngspice","native","criteria","params","out"):q.add_argument("--"+name,type=Path,required=True)
    main(q.parse_args())
