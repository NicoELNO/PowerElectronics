"""Compare the two compensation networks at matched line, load, corner and preconditioning."""
import csv, re, shutil, subprocess
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from analyze import csv_rows,save_csv,settling,BLUE,GOLD,TEAL

def collect_matched(native,out,volts=60):
    out.mkdir(parents=True,exist_ok=True)
    log=(native/'run.log').read_text(encoding='latin-1')
    m={x[1]:float(x[2]) for x in re.finditer(r'^([a-z0-9_]+)\s*=\s*([-+.\deE]+)',log,re.M)}
    if m.get('last',0)<.032001:raise RuntimeError('Settled baseline control unfinished')
    t,v,latch=np.loadtxt(native/'load_uniform.dat').T
    ix=np.flatnonzero(t>=.0199)[::8]
    if ix[-1]!=len(t)-1:ix=np.append(ix,len(t)-1)
    np.savetxt(out/f'matched_baseline_adverse_{volts}V.csv',np.c_[t[ix],v[ix],latch[ix]],delimiter=',',header='time_s,J2_V,latch_V',comments='',fmt='%.12g')
    before=m['j2before'];peak=m['peak_release'];rec=settling(t[ix],v[ix],.02400125)
    result={'input_V':volts,'before_V':before,'absolute_peak_V':peak,'rise_mV':1000*(peak-before),'return_min_V':m['return_v_min'],'recovery_to_11p88_12p12_ms':rec,'false_trip':m['event_fault']>=2.5,'precondition_drift_mV':1000*(m['precondition_end']-m['precondition_start']),'mean_19p45_to_19p55_ms_V':m['precondition_start'],'mean_19p85_to_19p95_ms_V':m['precondition_end'],'release_minus_report_12p0197_V_mV':1000*(before-12.0197),'within_5mV_report_corner':abs(before-12.0197)<=.005,'rise_at_most_360mV':peak-before<=.36,'absolute_peak_at_most_12p360V':peak<=12.36,'recovery_window_ms':8.0,'minimum_dwell_us':100}
    save_csv(out/f'matched_baseline_adverse_{volts}V_metrics.csv',[result]);return result

def simulate_matched(exe,source,work,out):
    work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    for name in ('case.cir','reference.lib','spice.rc','.spiceinit'):
        if (source/name).is_file():shutil.copyfile(source/name,work/name)
    subprocess.run([str(exe),'-b','-o','run.log','case.cir'],cwd=work,check=True)
    return collect_matched(work,out,int(source.name))

def compare(base_result_dir,base_nominal_waves,candidate,upper=None,caption='Corrective population'):
    upper=upper or candidate
    base_rows={int(r['input_V']):r for r in csv_rows(base_result_dir/'nominal_load_removal_and_return.csv')}
    candidate_rows={(r['corner'],int(r['input_V'])):r for r in csv_rows(candidate/'candidate_load_summary.csv')}
    controls={('nominal',v):(base_rows[v],base_nominal_waves/'load_waveforms'/f'{v}.csv') for v in (40,50,60)}
    for v in (40,50,60):
        mr=csv_rows(upper/f'matched_baseline_adverse_{v}V_metrics.csv')[0]
        controls['adverse',v]=(mr,upper/f'matched_baseline_adverse_{v}V.csv')
    rows=[];fig,axes=plt.subplots(2,3,figsize=(12,7.2),sharex=True,sharey='row')
    for ax,((corner,v),(base,bwav)) in zip(axes.ravel(),controls.items()):
        trial=candidate_rows[corner,v]; twav=candidate/(corner+'_source')/'load_waveforms'/f'{v}.csv'
        b=lambda k:float(base[k]);a=lambda k:float(trial[k])
        rows.append({'corner':corner,'input_V':v,'baseline_before_V':b('before_V'),'candidate_before_V':a('before_V'),'baseline_rise_mV':b('rise_mV'),'candidate_rise_mV':a('rise_mV'),'change_in_rise_mV':a('rise_mV')-b('rise_mV'),'baseline_absolute_peak_V':b('absolute_peak_V'),'candidate_absolute_peak_V':a('absolute_peak_V'),'baseline_rise_at_most_360mV':b('rise_mV')<=360,'candidate_rise_at_most_360mV':a('rise_mV')<=360,'baseline_peak_at_most_12p360V':b('absolute_peak_V')<=12.36,'candidate_peak_at_most_12p360V':a('absolute_peak_V')<=12.36,'baseline_return_min_V':b('return_min_V'),'candidate_return_min_V':a('return_min_V'),'change_in_return_min_mV':1000*(a('return_min_V')-b('return_min_V')),'baseline_recovery_ms':base['recovery_to_11p88_12p12_ms'],'candidate_recovery_ms':trial['recovery_to_11p88_12p12_ms'],'baseline_false_trip':base['false_trip'],'candidate_false_trip':trial['false_trip']})
        for path,label,color in ((bwav,'Baseline BOM',BLUE),(twav,caption,GOLD)):
            q=np.loadtxt(path,skiprows=1,delimiter=',');ax.plot((q[:,0]-.02000125)*1e3,q[:,1],lw=.95,color=color,label=label)
        ax.axhline(12.36,ls='--',lw=.8,color='#a33f42');ax.axvline(4,ls=':',lw=.8,color='#444')
        ax.axhspan(11.88,12.12,color=TEAL,alpha=.065)
        ax.set_title(f'{v} V · {corner}');ax.set_ylabel('J2 (V)');ax.grid(axis='y',alpha=.15)
    for ax in axes[-1]:ax.set_xlabel('Time from 5 A load removal (ms)')
    axes[0,0].legend(frameon=False,fontsize=8)
    fig.suptitle('Compensation networks under matched 4 ms load removal')
    fig.text(.01,.008,'Layout FW · PCB c641c32b · '+caption+' · 5 A → open for 4 ms → 5 A · 20.00125 ms preconditioning',fontsize=8,color='#404b54')
    fig.tight_layout(rect=(0,.035,1,1));fig.savefig(candidate/'matched_compensation_waveforms.png',dpi=180);plt.close(fig)
    save_csv(candidate/'matched_compensation_comparison.csv',rows)


def candidate_starting_points(candidate, regulated, upper=None):
    """Show actual pre-release mean and drift for each trial, retaining its corner."""
    dc = {int(r['line_V']):float(r['mean_j2']) for r in csv_rows(regulated)}
    upper=upper or candidate
    matched = {v:csv_rows(upper/f'matched_baseline_adverse_{v}V_metrics.csv')[0] for v in (40,50,60)}
    rows = []
    for corner in ('nominal', 'adverse'):
        for r in csv_rows(candidate/(corner+'_source')/'load.csv'):
            volts = int(r['line_V'])
            v0 = float(r['j2before'])
            drift = 1000*(float(r['precondition_end'])-float(r['precondition_start']))
            if corner == 'nominal':
                ref, label = dc[volts], 'baseline nominal 39-40 ms'
            else:
                ref, label = float(matched[volts]['before_V']), f'matched baseline adverse {volts} V at release'
            rows.append({'corner':corner,'input_V':volts,'candidate_mean_before_release_V':v0,
                         'mean_change_19p5_to_19p9ms_mV':drift,'drift_within_1mV':abs(drift)<=1,
                         'reference':label,'reference_V':ref,'candidate_minus_reference_mV':None if ref is None else 1000*(v0-ref)})
    save_csv(candidate/'candidate_starting_points.csv',rows)
    return rows


def summarize_upper_reference(out):
    rows=[]
    fig,axes=plt.subplots(3,1,figsize=(8.8,6.8),sharex=True,sharey=True)
    for ax,v in zip(axes,(40,50,60)):
        row=csv_rows(out/f'matched_baseline_adverse_{v}V_metrics.csv')[0]
        rows.append(row)
        q=np.loadtxt(out/f'matched_baseline_adverse_{v}V.csv',skiprows=1,delimiter=',')
        ax.plot((q[:,0]-.02000125)*1e3,q[:,1],color=BLUE,lw=1.)
        ax.axhline(12.36,ls='--',color=GOLD,lw=.8,label='12.360 V ceiling')
        ax.axvline(4,ls=':',color='#565d61',lw=.8,label='5 A restored')
        ax.axhspan(11.88,12.12,color=TEAL,alpha=.09,label='±1% recovery band')
        ax.set_ylabel('J2 (V)');ax.set_title(f'{v} V input',fontsize=10,loc='right',y=.77);ax.grid(axis='y',alpha=.14)
    axes[-1].set_xlabel('Time from load removal (ms)')
    fig.suptitle('Upper-reference specimen at 5 A • settled baseline RF7 and CF1')
    fig.legend(*axes[0].get_legend_handles_labels(),loc='lower center',bbox_to_anchor=(.5,.037),ncol=3,frameon=False,fontsize=8)
    fig.text(.01,.009,'Layout FW · PCB c641c32b · RF7 82 kΩ / CF1 8.2 nF nominal · 40 / 50 / 60 V · 4 ms open; 8 ms restored',fontsize=8,color='#434d56')
    fig.tight_layout(rect=(0,.10,1,.97));fig.savefig(out/'settled_upper_reference_load_removal_and_return.png',dpi=180);plt.close(fig)
    save_csv(out/'settled_upper_reference_load_removal_and_return.csv',rows)
    return rows
