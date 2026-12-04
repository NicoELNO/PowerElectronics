"""Plot the two different historical stress corners using the installed FW component."""
from pathlib import Path
import csv
import argparse
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

DEFAULT_ROOT=Path(__file__).resolve().parent/'results'
def csv_records(path):
    with path.open(encoding='utf-8-sig') as file:return list(csv.DictReader(file))
def width(t,v):
    i=int(np.argmax(v));half=v[i]/2;mask=v>half
    j=i;k=i
    while j>0 and mask[j-1]:j-=1
    while k+1<len(t) and mask[k+1]:k+=1
    if j==0 or k==len(t)-1:return float('nan')
    cross=lambda p,q:t[p]+(half-v[p])*(t[q]-t[p])/(v[q]-v[p])
    return (cross(k,k+1)-cross(j-1,j))*1e9
def plot(root=DEFAULT_ROOT):
    cases=csv_records(root/'vendor_witnesses.csv')
    identification=json.loads((root/'vendor_summary.json').read_text())['board_sha256'][:10]
    columns=[]
    fig,axes=plt.subplots(4,2,figsize=(10.2,8.0),layout='constrained')
    traces=(('winding_V','LCON1 differential (V)'),('J1_A','J1 current (A)'),('catch_A','ES3D current (A)'),('bus_V','Bridge bus (V)'))
    plt.rcParams.update({'axes.spines.right':False,'axes.spines.top':False})
    for j,(tag,label) in enumerate([('original_winding','Winding-voltage corner · 300 nH cable'),('original_current','Connector-current corner · 100 nH cable')]):
        for variant,caption,color in [('historical_values','Original F L and C sensitivity','#a4482e'),('WE_tolerance','Within Würth component range','#106b69')]:
            name=f'{tag}_60V_{variant}';wave=np.genfromtxt(root/'witness'/name/'waveform.csv',delimiter=',',names=True)
            row=next(r for r in cases if r['case']==name and float(r['tmax_ns'])==.12)
            columns.append(dict(case=name,peak_V=row['winding_max_V'],negative_peak_V=row['winding_min_V'],
                                current_peak_A=row['J1_peak_A'],positive_pulse_FWHM_ns=width(wave['t_s'],wave['winding_V']),
                                aggregate_above_60V_ns=float(row['above60_s'])*1e9,
                                aggregate_above_250V_ns=float(row['above250_s'])*1e9,
                                headroom_to_250_V=row['rating_margin_V']))
            for i,(signal,unit) in enumerate(traces):
                ax=axes[i,j]
                unit_factor=1e6 if i==3 else 1e9
                ax.plot(wave['t_s']*unit_factor,wave[signal],color=color,lw=1.1,label=caption)
                ax.set_xlim(0,20 if i==3 else 800)
                ax.set_xlabel('Time from closing contact (µs)' if i==3 else 'Time from closing contact (ns)',fontsize=8)
                ax.grid(alpha=.22);ax.spines[['right','top']].set_visible(False)
                if j==0:ax.set_ylabel(unit,fontsize=9)
                if i==0:ax.set_title(label,fontsize=10)
        axes[0,j].axhline(0,color='.45',lw=.6)
    fig.suptitle(f'Layout F · {identification} · 60 V cold plug-in, 10 ns source edge',fontsize=14)
    axes[0,0].legend(loc='upper right',fontsize=7)
    fig.savefig(root/'historical_corners_60V.png',dpi=180);plt.close(fig)
    with (root/'historical_pulse_widths.csv').open('w',newline='',encoding='utf-8-sig') as f:
        wr=csv.DictWriter(f,columns[0]);wr.writeheader();wr.writerows(columns)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results',type=Path,default=DEFAULT_ROOT)
    plot(parser.parse_args().results)
