"""Measure closed-path return ratio using signed multisine tests on a switching bridge."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE=Path(__file__).resolve().parent
FREQUENCIES=np.array([800,1000,1200,1400,1600,1800,2000,2400,3000,3800,4600],float)
AMPLITUDE_V=.003
WINDOW_START=.0075
WINDOW_END=.0125

def prepare(seed, out, scale=1, expected_rp1=37999.2):
    template=(seed/'case.cir').read_text(encoding='latin1')
    assert re.search(r'^Rf1 .* 38000\s*$',template,re.M)
    fitted=float(re.search(r'^Racc_top\s+out\s+accp\s+([0-9.]+)\s*$',template,re.M)[1])
    assert abs(fitted-expected_rp1)<1e-5
    assert 'Rfw_winding' in template
    # Bind the extracted bypass capacitances to the physical winding terminal.
    # A separate current-protection signal also carries the 'guarded' alias.
    raw=re.search(r'^Lj1guard\s+\S+\s+(\S+)',template,re.M|re.I)[1]
    for element,end in (('Ccross15','f_feed'),('Ccross16','filt_in'),('Ccross17','bus')):
        template,count=re.subn(r'^('+element+r')\s+(?:guarded|j1protected)\s+('+end+r')\b',rf'\1 {raw} \2',template,flags=re.M|re.I)
        assert count==1,element
    for polarity in (1,-1):
        tile=out/('plus' if polarity==1 else 'minus')
        tile.mkdir(exist_ok=True,parents=True)
        for src in seed.iterdir():
            if src.suffix.lower()=='.lib' or src.name in ('.spiceinit','spice.rc'):
                shutil.copyfile(src,tile/src.name)
        circuit=template.split('.control',1)[0]
        circuit=re.sub(r'^\.save.*\n','',circuit,flags=re.M|re.I)
        circuit=re.sub(r'^\.tran .*$', '.tran 125n 12.5m 2.4m 55n uic',circuit,flags=re.M|re.I)
        # A voltage source in series with the input of the high-impedance PWM command
        # leaves the physical Type II and precision feedback loops closed at DC.
        original='min(V(vcommand),V(ss))'
        assert circuit.count(original)==1
        circuit=circuit.replace(original,'min(V(fradrive),V(ss))')
        phases=-np.pi*np.arange(len(FREQUENCIES))*(np.arange(len(FREQUENCIES))-1)/len(FREQUENCIES)
        terms=[f'sin(6.283185307179586*{f:g}*time+({ph:.15g}))' for f,ph in zip(FREQUENCIES,phases)]
        circuit+='\n* Sinusoidal injection between the optocoupler command and PWM input.\n'
        circuit+=f'Bfra fradrive vcommand V={polarity*AMPLITUDE_V*scale:.12g}*min(1,max(0,(time-.0006)/.0007))*('+'+'.join(terms)+')\n'
        circuit+='.save v(vcommand) v(fradrive) v(out) v(mem) v(servo)\n.control\nset numdgt=12\nrun\n'
        circuit+='let end_time=time[length(time)-1]\nprint end_time\nmeas tran fault max v(mem) from=2.5m to=12.5m\n'
        circuit+='linearize v(vcommand) v(fradrive) v(out) v(mem) v(servo)\nset wr_singlescale\n'
        circuit+='wrdata uniform.dat v(vcommand) v(fradrive) v(out) v(mem) v(servo)\nquit\n.endc\n.end\n'
        (tile/'case.cir').write_text(circuit,encoding='latin1')

def simulate(d,binary):
    proc=subprocess.run([binary,'-b','-o','run.log','case.cir'],cwd=d,stdout=subprocess.DEVNULL,
                        creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
    s=(d/'run.log').read_text(errors='replace')
    assert proc.returncode==0 and not re.search('aborted|fatal error|doAnalyses:.*timestep',s,re.I),d
    assert abs(float(re.search(r'^end_time\s*=\s*(\S+)',s,re.M)[1])-WINDOW_END)<1e-8,d
    assert float(re.search(r'^fault\s*=\s*(\S+)',s,re.M)[1])<1,d

def measured(out, scale, reference=None, title=None, fast_reference=None):
    # Interpolate both runs to an exactly periodic analysis grid. DFT amplitudes are
    # time weighted, independent of ngspice's adaptive internal switching-grid density.
    sides=('plus','minus')
    packed=out/'native_waveforms.npz'
    if all((out/side/'uniform.dat').is_file() for side in sides):
        waveform=[np.loadtxt(out/side/'uniform.dat') for side in sides]
        np.savez_compressed(packed,**dict(zip(sides,waveform)))
    else:
        with np.load(packed) as captured:
            waveform=[captured[side] for side in sides]
    for w in waveform:assert w[0,0]<.00251 and w[-1,0]>WINDOW_END-3e-7
    def response(start,stop):
        t=np.arange(round((stop-start)/2.5e-7))*2.5e-7+start
        z=[np.array([np.interp(t,w[:,0],w[:,k]) for k in (1,2,3)]) for w in waveform]
        k=2/len(t)*np.exp(-2j*np.pi*FREQUENCIES[:,None]*t)
        obs=(z[0]-z[1])/2
        returned,drive,voltage= k@obs[0], k@obs[1], k@obs[2]
        ratio=-returned/drive
        return ratio,np.abs(drive-returned),np.abs(voltage),np.mean(z[0][2]),np.mean(z[1][2])
    ratio,injected,output,dc_plus,dc_minus=response(WINDOW_START,WINDOW_END)
    prior,_,_,_,_=response(WINDOW_START-.005,WINDOW_END-.005)
    assert np.max(np.abs(injected/(scale*AMPLITUDE_V)-1))<.015
    db=20*np.log10(abs(ratio));phase=np.unwrap(np.angle(ratio))*180/np.pi
    phase-=np.rint((phase[0]+90)/360)*360
    crosses=np.flatnonzero(np.diff(np.signbit(db)))
    assert len(crosses)==1,(db,phase)
    j=crosses[0]; weight=-db[j]/(db[j+1]-db[j])
    fc=FREQUENCIES[j]*(FREQUENCIES[j+1]/FREQUENCIES[j])**weight
    pm=180+phase[j]+(phase[j+1]-phase[j])*weight
    ref=None
    if reference and reference.is_file():
        with reference.open(encoding='utf-8-sig') as file:
            data=[r for r in csv.DictReader(file) if float(r['vin'])==50 and r['family']=='nominal']
        freq=np.array([float(r['f_Hz']) for r in data])
        def form(kind):
            return np.array([10**(float(r[kind+'_dB'])/20)*np.exp(1j*np.radians(float(r[kind+'_phase_deg']))) for r in data])
        fast,slow=form('fast'),form('slow')
        coupled=fast+slow*(1+fast)
        ref=np.interp(np.log(FREQUENCIES),np.log(freq),20*np.log10(abs(coupled)))
        ref_phase=np.interp(np.log(FREQUENCIES),np.log(freq),np.unwrap(np.angle(coupled))*180/np.pi)
    if fast_reference is not None:
        with fast_reference.open(encoding='utf-8-sig') as file:
            data=[r for r in csv.DictReader(file) if int(r['input_V'])==50 and r['family']=='nominal'
                  and r['optical_specimen']=='Fixed device, 25 C']
        freq=np.array([float(r['Hz']) for r in data])
        assert len(freq)>20 and min(freq)<min(FREQUENCIES) and max(freq)>max(FREQUENCIES)
        ref=np.interp(np.log(FREQUENCIES),np.log(freq),[float(r['fast_dB']) for r in data])
        ref_phase=np.rad2deg(np.interp(np.log(FREQUENCIES),np.log(freq),
                        np.unwrap(np.deg2rad([float(r['fast_deg']) for r in data]))))
    with (out/'switched_response.csv').open('w',newline='') as file:
        wr=csv.writer(file)
        scope='fast' if fast_reference is not None else 'both'
        wr.writerow(['f_Hz','loop_dB','phase_deg','injection_Vpk','output_Vpk','late_vs_early_dB','late_vs_early_deg',f'sampled_{scope}_dB',f'sampled_{scope}_phase_deg'])
        for i,f in enumerate(FREQUENCIES):
            wr.writerow([f,db[i],phase[i],injected[i],output[i],20*np.log10(abs(ratio[i]/prior[i])),np.angle(ratio[i]/prior[i],deg=True),
                         ref[i] if ref is not None else '',ref_phase[i] if ref is not None else ''])
    result=dict(crossover_Hz=fc,phase_margin_deg=pm,bracket_Hz=list(FREQUENCIES[j:j+2]),last_window_s=[WINDOW_START,WINDOW_END],
                tone_amplitude_V=scale*AMPLITUDE_V,J2_DC_plus=dc_plus,J2_DC_minus=dc_minus,
                largest_window_gain_shift_dB=max(abs(20*np.log10(abs(ratio/prior)))),
                largest_window_phase_shift_deg=max(abs(np.angle(ratio/prior,deg=True))))
    for polarity,w in zip(sides,waveform):
        selected=w[(w[:,0]>=WINDOW_START)&(w[:,0]<=WINDOW_END)]
        observed=selected[:,3]
        result[f'J2_min_{polarity}_V']=float(np.min(observed))
        result[f'J2_max_{polarity}_V']=float(np.max(observed))
        result[f'VCOMMAND_mean_{polarity}_V']=float(np.mean(selected[:,1]))
    if fast_reference is not None:
        db0=np.array([float(r['fast_dB']) for r in data])
        ph0=np.rad2deg(np.unwrap(np.deg2rad([float(r['fast_deg']) for r in data])))
        ys=np.flatnonzero(np.diff(np.signbit(db0)))
        assert len(ys)==1
        i=ys[0];t=-db0[i]/(db0[i+1]-db0[i])
        fc0=freq[i]*(freq[i+1]/freq[i])**t
        pm0=180+ph0[i]+t*(ph0[i+1]-ph0[i])
        result.update(sampled_fast_crossover_Hz=fc0,sampled_fast_PM_deg=pm0,
                      switched_minus_sampled_Hz=fc-fc0,switched_minus_sampled_deg=pm-pm0)
    (out/'result.json').write_text(json.dumps(result,indent=2))
    print(result,flush=True)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(2,1,sharex=True,figsize=(7.1,5),layout='constrained')
    for axis,kind,pred in [(ax[0],db,ref),(ax[1],phase,ref_phase if ref is not None else None)]:
        axis.semilogx(FREQUENCIES,kind,'o-',color='#12686a',label='Switched injection · 16 kHz optical pole')
        if pred is not None:
            label='Sampled fast loop · 16 kHz optical pole' if fast_reference is not None else 'Sampled plant · 10 kHz optical pole'
            axis.semilogx(FREQUENCIES,pred,'--',color='#a4412d',label=label)
        axis.grid(alpha=.22);axis.spines[['right','top']].set_visible(False)
    ax[0].axhline(0,color='.4',lw=.8);ax[0].legend(fontsize=8);ax[0].set_ylabel('Return ratio (dB)')
    for axis,ordinate,label,offset in ((ax[0],0,f'{fc/1000:.3f} kHz',(6,10)),(ax[1],pm-180,f'{pm:.2f}° margin',(6,-17))):
        axis.plot(fc,ordinate,'o',markerfacecolor='white',markeredgecolor='#12686a',markersize=5)
        axis.annotate(label,(fc,ordinate),xytext=offset,textcoords='offset points',size=8,color='#174342')
    ax[1].set(xlabel='Injection frequency (Hz)',ylabel='Phase (degrees)')
    fig.suptitle(title or 'Layout FW · 50 V, 5 A · both loops closed\nPopulated Type II network, nominal optocoupler',fontsize=12)
    fig.savefig(out/'switched_loop_injection.png',dpi=180);plt.close(fig)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=Path);p.add_argument('--out',type=Path,default=HERE)
    p.add_argument('--scale',type=float,default=1);p.add_argument('--score-only',action='store_true')
    p.add_argument('--reference',type=Path,default=HERE.parents[1]/'simulation_FW/results/protected_spice_bode.csv')
    p.add_argument('--ngspice',default=os.getenv('NGSPICE') or shutil.which('ngspice_con') or shutil.which('ngspice'))
    a=p.parse_args();a.out=a.out.resolve()
    if not a.score_only:
        if a.seed:prepare(a.seed,a.out,a.scale)
        assert a.ngspice,'Set NGSPICE to the console executable'
        with ThreadPoolExecutor(2) as pool:list(pool.map(lambda name:simulate(a.out/name,str(Path(a.ngspice).resolve())),('plus','minus')))
    measured(a.out,a.scale,a.reference)
