"""Compare observed FW8 40 V return peaks, including only samples before true solver stop."""
import csv, json, re, sys
from pathlib import Path
import numpy as np
from scipy.signal import find_peaks

import argparse
from analysis_common import first_order,read_observation
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--source",type=Path,default=Path(__file__).resolve().parent/"source")
p.add_argument("--out",type=Path,required=True)
a=p.parse_args()
root=a.source
outdir=a.out;outdir.mkdir(exist_ok=True,parents=True)
rows=[]
for mode in ("native","averaged"):
    if mode == "native":
        src=root/"native"
        end=float(re.search(r"^end_time\s*=\s*(\S+)",(src/"case.log").read_text(),re.M)[1])
        a=read_observation(root,"native"); a=a[a[:,0]<=end]
        t,vo,mem,cmd,cur,bus,servo=a.T
        ic=json.loads((src/"conditions.json").read_text())["initialized_capacitor_and_inductor_states"]["Ccmdadd1"]
        cf3=first_order(t,cmd,.010725,ic)
        t=t+.049-.04400125
        gate=np.full(t.shape,float("nan"))
    else:
        src=root/"averaged"
        t,vo,cmd,cur,servo,led,gate,cf3=read_observation(root,"averaged").T
        t=t-.00600125
    tt=np.arange(max(0,t[0]),t[-1]-5e-6,5e-6)+2.5e-6
    # One value per 5 us PWM period, integrated over 64 equally spaced observations.
    sample_points=tt[:,None]+(np.arange(64)-31.5)[None,:]*5e-6/64
    y=np.array([np.interp(sample_points,t,k).mean(axis=1) for k in (vo,cmd,cur,servo,cf3,gate)])
    peaks,_=find_peaks(y[0],distance=40,prominence=.025)
    if mode=="averaged":print("last",y[:,-1])
    for i,p in enumerate(peaks):
        complete=i+1<len(peaks)
        q=peaks[i+1] if complete else len(tt)-1
        m=p+np.argmin(y[0,p:q+1])
        window=y[:,p:q+1]
        row=dict(model=mode,paired=complete,peak_ms=1000*tt[p],peak_V=y[0,p],low_ms=1000*tt[m],low_V=y[0,m],peak_to_following_trough_mV=1000*(y[0,p]-y[0,m]),period_ms=1000*(tt[q]-tt[p]) if complete else "",command_min_V=window[1].min(),command_max_V=window[1].max(),current_min_A=window[2].min(),current_max_A=window[2].max(),servo_at_peak_V=y[3,p],CF3_at_peak_V=y[4,p],OV_gate_max_V=window[5].max())
        if complete:
            row["cycle_mean_J2_V"]=np.trapezoid(window[0],tt[p:q+1])/(tt[q]-tt[p])
            row["slow_servo_drift_V_per_s"]=(y[3,q]-y[3,p])/(tt[q]-tt[p])
        else:
            row["cycle_mean_J2_V"]=""
            row["slow_servo_drift_V_per_s"]=""
        rows.append(row)
        print(mode,round(row["peak_ms"],4),"peak",round(row["peak_V"],5),"low",round(row["low_V"],5),"span_mV",round(row["peak_to_following_trough_mV"],2),"cmd",round(row["command_min_V"],4),round(row["command_max_V"],4),"servo",round(y[3,p],5),"CF3",round(y[4,p],5),"OVgate",round(row["OV_gate_max_V"],4))
with (outdir/"observed_40V_recovery_cycles.csv").open("w",newline="") as out:
    w=csv.DictWriter(out,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
