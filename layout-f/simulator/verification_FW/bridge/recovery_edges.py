"""Measure complete rising VDS traversals on the full native two-pulse waveform."""
import csv
from pathlib import Path
import numpy as np


def recovery_edges(wave, line, devices, board_sha256, folder):
    """Use linear interpolation at ten/ninety percent of J1. Keep raw steps, diode current and charge separately."""
    time=wave[:,0];lo=.1*line;hi=.9*line;rows=[]
    for side,ref in enumerate(devices):
        diode=wave[:,19+side];charge=wave[:,21+side]
        for column,node in [(1+side,'die'),(3+side,'package')]:
            v=wave[:,column]
            starts=np.flatnonzero((v[:-1]<=lo)&(v[1:]>lo));ends=np.flatnonzero((v[:-1]<hi)&(v[1:]>=hi))
            for i,start in enumerate(starts):
                k=np.searchsorted(ends,start)
                if k==len(ends):continue
                end=ends[k]
                if i+1<len(starts) and starts[i+1]<=end:continue
                def at(index,value):
                    frac=(value-v[index])/(v[index+1]-v[index]);return time[index]+frac*(time[index+1]-time[index])
                t10=at(start,lo);t90=at(end,hi)
                if t90<=t10:raise ValueError(f'Invalid edge in {folder}')
                idx=np.arange(start,end+1);dt=time[idx+1]-time[idx];idx=idx[dt>5e-15]
                if not len(idx):continue
                dv=(v[idx+1]-v[idx])/(time[idx+1]-time[idx])*1e-9;peak=idx[int(np.argmax(dv))]
                window=slice(max(0,int(np.searchsorted(time,t10-100e-9))),end+2);ts=time[window];di=diode[window];sel=np.diff(ts)>5e-15
                rows.append(dict(board_sha256=board_sha256,J1_V=line,device=ref,node=node,t10_s=t10,t90_s=t90,
                            voltage_range_V=hi-lo,duration_ns=(t90-t10)*1e9,average_10_90_V_per_ns=(hi-lo)/(t90-t10)*1e-9,
                            raw_rising_peak_inside_traversal_V_per_ns=float(dv.max()),raw_peak_at_s=time[peak],
                            device_diode_A_at_10pct=np.interp(t10,time[start:start+2],diode[start:start+2]),
                            device_diode_A_at_90pct=np.interp(t90,time[end:end+2],diode[end:end+2]),
                            device_diode_A_min_from_100ns_before_10pct=float(di.min()),device_diode_A_max_from_100ns_before_10pct=float(di.max()),
                            diode_abs_dIdt_max_A_per_us_from_100ns_before_10pct=float(np.max(np.abs(np.diff(di)[sel]/np.diff(ts)[sel])))*1e-6,
                            diode_charge_C_at_10pct=np.interp(t10,time[start:start+2],charge[start:start+2]),
                            diode_charge_C_at_90pct=np.interp(t90,time[end:end+2],charge[end:end+2])))
    if not rows:raise ValueError(f'No complete 10–90 percent rising transition in {folder}')
    with (Path(folder)/'recovery_edges.csv').open('w',newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    return rows
