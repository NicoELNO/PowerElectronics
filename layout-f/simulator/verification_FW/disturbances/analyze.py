"""Report physical line, load-release and protection responses of Layout FW."""
import argparse
import csv
import json
from pathlib import Path
import re
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

HERE=Path(__file__).resolve().parent
BLUE,GOLD,TEAL,PURPLE='#245987','#a25524','#16756f','#714881'
LOW,HIGH,DWELL=11.88,12.12,100e-6

def csv_rows(file):
    with file.open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))

def save_csv(file,rows):
    with file.open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)

def settling(t,y,start):
    mask=t>=start;t=t[mask];y=y[mask]
    outside=np.flatnonzero((y<LOW)|(y>HIGH))
    if not len(t) or len(outside) and outside[-1]==len(t)-1:
        return None
    if len(outside):
        i=outside[-1]
        threshold=LOW if y[i]<LOW else HIGH
        crossed=t[i]+(threshold-y[i])*(t[i+1]-t[i])/(y[i+1]-y[i])
    else:
        crossed=start
    return (crossed-start)*1e3 if t[-1]-crossed>=DWELL else None

def read_cases(results,group):
    rows=csv_rows(results/(group+'.csv'))
    if {int(r['line_V']) for r in rows}!={40,50,60}:raise ValueError(f'Incomplete {group} simulations')
    return sorted(rows,key=lambda r:int(r['line_V']))

def load_cases(results,out,nominal=False,stem=None,session=None):
    stem=stem or ('nominal_load_removal_and_return' if nominal else 'load_removal_and_return')
    session=session or ('Nominal components, settled 5 A' if nominal else 'Adverse components, 2 ms warm start')
    summaries=[];fig,axes=plt.subplots(3,1,figsize=(8.8,6.8),sharex=True)
    for ax,r in zip(axes,read_cases(results,'load')):
        volts=int(r['line_V'])
        source=results/'load_waveforms'/f'{volts}.csv'
        t,v,latch=np.loadtxt(source,delimiter=',',skiprows=1,encoding='utf-8-sig').T
        if not np.isclose(t[-1],float(r['last']),atol=1.1e-6) or np.max(np.diff(t))>1.0e-6:
            raise ValueError(f'Incomplete {volts} V load waveform')
        release=float(r.get('release_ms') or 2.00125)/1000.; restore=float(r.get('restore_ms') or 6.00125)/1000.
        before=float(r['j2before']);peak=float(r['peak_release']);rise=peak-before
        peak_latch=max(float(r['event_fault']),float(np.max(latch)))
        summaries.append(dict(input_V=volts,open_time_ms=release*1000.,restore_ms=restore*1000.,before_V=before,rise_mV=1000*rise,absolute_peak_V=peak,rise_below_360mV=rise<=.360,absolute_peak_at_most_12p360V=peak<=12.360,return_min_V=float(r['return_v_min']),recovery_to_11p88_12p12_ms=settling(t,v,restore),recovery_window_ms=round((float(r['last'])-restore)*1e3,6),minimum_dwell_us=100,last_100us_mean_V=float(np.mean(v[t>=t[-1]-.0001])),last_sample_V=float(v[-1]),max_latch_observed_V=peak_latch,false_trip=bool(peak_latch>=2.5)))
        ax.plot((t-release)*1e3,v,color=BLUE,lw=1.0);ax.axhspan(LOW,HIGH,color=TEAL,alpha=.11,label='±1% recovery band')
        ax.axhline(12.36,color=GOLD,ls='--',lw=.8,label='12.360 V ceiling');ax.axvline(4,color='#5a6064',ls=':',lw=.8,label='5 A restored')
        ax.annotate(f'{volts} V input',(.985,.87),xycoords='axes fraction',ha='right',va='top',fontsize=9)
        ax.set_ylabel('J2 (V)');ax.grid(axis='y',alpha=.14)
    axes[-1].set_xlabel('Time from 5 A load removal (ms)');fig.suptitle(session+' • 4 ms load removal and return to 5 A')
    fig.text(.01,.009,'Layout FW · PCB c641c32b · 40 / 50 / 60 V · 5 A → open for 4 ms → 5 A · '+session,fontsize=8,color='#434d56')
    fig.legend(*axes[0].get_legend_handles_labels(),loc='lower center',bbox_to_anchor=(.5,.032),ncol=3,frameon=False,fontsize=8)
    fig.tight_layout(rect=(0,.09,1,.97));fig.savefig(out/(stem+'.png'),dpi=180);plt.close(fig)
    save_csv(out/(stem+'.csv'),summaries)

def overload_cases(results,out,primary_work=None):
    rows=[];waveforms={}
    for r in read_cases(results,'overload'):
        volts=int(r['line_V']);v=lambda key:float(r[key])
        row=dict(input_V=volts,fault_resistance_ohm=1.2,fault_onset_ms=5.,comparator_delay_from_fault_us=(v('comparator_at')-.005)*1e6,latch_delay_from_fault_us=(v('latch_at')-.005)*1e6,primary_at_comparator_A=v('primary_at_comparator'),choke_at_comparator_A=v('choke_at_comparator'),primary_at_latch_A=v('primary_at_latch'),choke_at_latch_A=v('choke_at_latch'),peak_primary_after_fault_A=v('event_primary'),peak_choke_after_fault_A=v('event_current'),choke_margin_to_8p50_A=8.50-v('event_current'),gate_block_delay_from_fault_us=(v('block_at')-.005)*1e6,last_time_ms=v('last')*1e3,latched=v('event_fault')>=2.5)
        rows.append(row)
        path=results/'overload_waveforms'/f'{volts}.dat'
        if not path.exists() and primary_work:path=primary_work/'cases'/'overload'/str(volts)/'fw_fault_native.dat'
        if path.exists():
            data=np.loadtxt(path);t=data[:,0];mask=(t>=v('comparator_at')-2e-6)&(t<=v('latch_at')+2e-6)
            subset=data[mask];waveforms[volts]=(t[mask]-v('comparator_at'))*1e6,subset[:,1:]
            np.savetxt(out/f'overload_{volts}V_native_window.csv',subset,delimiter=',',header='time_s,primary_A,choke_A,comparator_V,latch_V',comments='',fmt='%.11g')
    save_csv(out/'overload_trip.csv',rows)
    fig,ax=plt.subplots(1,2,figsize=(8.6,3.8));x=np.arange(3)
    for i,seriesA,seriesB,lblA,lblB in [(0,'primary_at_comparator_A','primary_at_latch_A','At comparator','At latch'),(1,'choke_at_latch_A','peak_choke_after_fault_A','At latch','Post-fault peak')]:
        ax[i].scatter(x-.1,[r[seriesA] for r in rows],label=lblA,color=BLUE,s=36)
        ax[i].scatter(x+.1,[r[seriesB] for r in rows],label=lblB,color=GOLD,marker='D',s=34)
        if i:ax[i].axhline(8.5,color='#a23736',ls='--',lw=.9,label='8.50 A limit')
        ax[i].set_xticks(x,labels=[str(r['input_V']) for r in rows]);ax[i].set_xlim(-.48,2.48);ax[i].set_xlabel('Input voltage (V)')
        ax[i].legend(loc='best',fontsize=8,frameon=False);ax[i].grid(alpha=.16)
    ax[0].set_ylabel('Primary shunt current (A)');ax[1].set_ylabel('Output choke current (A)')
    fig.suptitle('1.20 Ω overload • current at the comparator and protection latch')
    fig.text(.01,.009,'Layout FW · PCB c641c32b · 40 / 50 / 60 V · 5 A to 1.20 Ω in 1 µs at 5 ms',fontsize=8,color='#434d56')
    fig.tight_layout(rect=(0,.05,1,1));fig.savefig(out/'overload_currents.png',dpi=180);plt.close(fig)
    if len(waveforms)==3:
        fig,axes=plt.subplots(3,2,figsize=(9,7),sharex=True)
        for (left,right),(volts,(t,probes)) in zip(axes,waveforms.items()):
            left.plot(t,probes[:,0],color=BLUE,label='Primary');left.plot(t,probes[:,1],color=GOLD,label='Choke')
            right.plot(t,probes[:,2],color=TEAL,label='Comparator input');right.plot(t,probes[:,3],color=PURPLE,label='Latch')
            left.set_ylabel(f'{volts} V • current (A)');right.set_ylabel('Signal (V)')
            for a in (left,right):a.axvline(0,color='#666',ls=':',lw=.7);a.grid(alpha=.14)
        axes[0,0].legend(frameon=False,fontsize=8);axes[0,1].legend(frameon=False,fontsize=8)
        for a in axes[-1]:a.set_xlabel('Time from comparator crossing (µs)')
        fig.suptitle('Native 1.20 Ω fault waveforms');fig.text(.01,.009,'Layout FW · PCB c641c32b · 40 / 50 / 60 V · 5 A to 1.20 Ω in 1 µs at 5 ms',fontsize=8,color='#434d56');fig.tight_layout(rect=(0,.04,1,1));fig.savefig(out/'overload_waveforms.png',dpi=180);plt.close(fig)

def line_case(case,out):
    log=(case/'line.log').read_text(encoding='latin-1')
    measures={m[1]:float(m[2]) for m in re.finditer(r'^([a-z0-9_]+)\s*=\s*([-+.\deE]+)',log,re.M)}
    if 'line_end' not in measures or not np.isclose(measures['line_end'],.030,rtol=0,atol=1e-8):raise ValueError('Incomplete line transient')
    raw=case/'line_uniform.dat'
    if raw.exists():
        t,j1,bus,v,latch=np.loadtxt(raw).T;src=j1
        if t[-1]<.02999 or np.any(np.diff(t)<=0):raise ValueError('Invalid native line trace')
        result={**measures,'recovery_to_12V_1pct_after_downramp_ms':settling(t,v,.0231),'minimum_dwell_us':100}
        from scipy.signal import find_peaks
        dt=float(np.median(np.diff(t)))
        period=max(1,int(round(5e-6/dt)))
        bus_cycle_mean=np.convolve(bus,np.ones(period)/period,mode='same')
        ringing=[]
        for transition,end,sign,settled in [('40 to 60 V',.0201,1,.0225),('60 to 40 V',.0231,-1,.0295)]:
            baseline=float(np.mean(bus[(t>=settled)&(t<settled+.0003)]))
            samples=np.flatnonzero((t>end)&(t<end+.0015))
            found=find_peaks(sign*bus_cycle_mean[samples],distance=max(1,round(100e-6/dt)),prominence=.05)[0]
            loc=samples[found[:4]]
            if len(loc)<2:continue
            amplitude=sign*(bus_cycle_mean[loc]-baseline)
            for idx,pt in enumerate(loc):
                ringing.append(dict(J1_transition=transition,load_A=5,extremum=idx+1,time_after_ramp_us=1e6*(t[pt]-end),
                    bus_one_cycle_mean_V=bus_cycle_mean[pt],settled_bus_mean_V=baseline,excursion_magnitude_V=amplitude[idx],
                    next_extremum_frequency_Hz=1/(t[loc[idx+1]]-t[pt]) if idx+1<len(loc) else '',
                    next_to_current_amplitude=amplitude[idx+1]/amplitude[idx] if idx+1<len(loc) and amplitude[idx]>0 else ''))
        if ringing:save_csv(out/'line_ringing.csv',ringing)
        if (case/'line_equivalence.json').exists():
            origin=json.loads((case/'line_equivalence.json').read_text())
            if not origin['measurements_transferred']:raise ValueError('Equivalent line test lacks source measurements')
            result.update(measured_board_sha256=origin['measured_board_sha256'],assessed_board_sha256=origin['assessed_board_sha256'],
                matching_active_lines_sha256=origin['matching_active_lines_sha256'])
        (out/'line_result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        starts=np.arange(0,len(t),20)
        waves=[]
        for i,k in enumerate(starts):
            e=starts[i+1] if i+1<len(starts) else len(t)
            q=slice(k,e);waves.append(dict(time_s=t[k],source_V=src[k],J1_V=j1[k],J1_min_V=np.min(j1[q]),J1_max_V=np.max(j1[q]),bus_V=bus[k],bus_min_V=np.min(bus[q]),bus_max_V=np.max(bus[q]),J2_V=v[k],J2_min_V=np.min(v[q]),J2_max_V=np.max(v[q]),latch_max_V=np.max(latch[q])))
        save_csv(out/'line_waveforms.csv',waves)
    else:
        result=json.loads((out/'line_result.json').read_text());waves=csv_rows(out/'line_waveforms.csv')
    vec=lambda k:np.array([float(w[k]) for w in waves]);tm=1e3*(vec('time_s')-.020)
    fig,ax=plt.subplots(3,1,figsize=(9,6.8),sharex=True,gridspec_kw={'height_ratios':[1.5,1.3,.55]})
    for key,label,color in [('J1','J1',BLUE),('bus','Bridge bus',GOLD)]:
        ax[0].plot(tm,vec(key+'_V'),lw=1,label=label,color=color,ls='-' if key=='J1' else '--')
    ax[0].legend(loc='upper right',ncol=2);ax[0].set_ylabel('Input (V)')
    ax[1].fill_between(tm,vec('J2_min_V'),vec('J2_max_V'),color=BLUE,alpha=.25)
    ax[1].plot(tm,vec('J2_V'),color=BLUE,lw=.8);ax[1].axhspan(LOW,HIGH,color=TEAL,alpha=.11);ax[1].set_ylabel('J2 (V)')
    ax[2].plot(tm,vec('latch_max_V'),color=PURPLE,lw=1);ax[2].axhline(2.5,color='#60656b',ls='--',lw=.7);ax[2].set(ylim=(-.25,5.25),ylabel='Latch (V)',xlabel='Time from start of the 40 → 60 V line ramp (ms)')
    for a in ax:
        a.set_xlim(-.5,10);a.grid(axis='y',alpha=.15)
        for lo,hi in [(0,.1),(3.,3.1)]:a.axvspan(lo,hi,color='#555555',alpha=.12)
    record=case/'conditions.json'
    revision=json.loads(record.read_text())['parent_or_routed_board'][:10] if record.exists() else 'c641c32b'
    fig.suptitle('40 → 60 → 40 V at 5 A');fig.text(.01,.009,f'Layout F · PCB {revision} · 5 A · J1 ramps 100 µs · high hold 2.9 ms',fontsize=8,color='#434d56');fig.tight_layout(rect=(0,.04,1,1));fig.savefig(out/'line_disturbance.png',dpi=180);plt.close(fig)
    table=[]
    for tag,a,b in [('initial_drift',19.,19.4),('before',19.5,20.),('ascent',20.,20.1),('high',20.1,23.),('high_end',22.5,23.),('descent',23.,23.1),('recovery',23.1,30.),('final',29.5,30.),('event',20.,30.)]:
        stats={f'{name}_{op}_V':result[f'{tag}_{key}_{op}'] for key,name in [('j1','J1'),('bus','Bridge_bus'),('j2','J2'),('fault','fault_latch')] for op in ('min','max','avg')}
        table.append({'period':tag,'start_ms':a,'end_ms':b,**stats})
    save_csv(out/'line_metrics.csv',table)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('studies',nargs='*',default=['line','nominal-load','load','overload'])
    parser.add_argument('--out',type=Path,default=HERE)
    parser.add_argument('--line-case',type=Path,default=HERE/'line_case_settled')
    parser.add_argument('--results',type=Path,default=HERE.parents[1]/'simulation_FW'/'results')
    parser.add_argument('--primary-work',type=Path)
    parser.add_argument('--nominal-results',type=Path,default=HERE/'nominal_load_results')
    args=parser.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    for study in args.studies:
        if study=='line':line_case(args.line_case,out)
        elif study=='load':load_cases(args.results,out)
        elif study=='nominal-load':load_cases(args.nominal_results,out,True)
        elif study=='overload':overload_cases(args.results,out,args.primary_work)
        else:raise ValueError(study)
        print(study,'complete')
