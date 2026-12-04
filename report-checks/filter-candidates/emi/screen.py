"""Steady periodic differential emissions, port network, component sweeps and ngspice check."""
import csv, math, argparse, subprocess
from dataclasses import dataclass, replace, fields, asdict
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE=Path(__file__).resolve().parent
F=np.arange(1,307)*100_000.
BAND=(F>=150_000)&(F<=30_000_000)
VIN=(40,50,60)
def limit(f):
    return np.where(f<.5e6,56.-10.*np.log10(f/.15e6)/np.log10(.5/.15),np.where(f<=5.e6,46.,50.))
def level(vrms):
    return 20*np.log10(np.maximum(np.abs(vrms),1e-18)/1e-6)
def parallel(a,b):
    return 1/(1/a+1/b)
@dataclass(frozen=True)
class Values:
    L:float=10.
    C:float=10.
    dcr:float=.012
    cp:float=30. # pF parallel self-capacitance of input choke
    esl:float=12. # nH total HF shunt branch inductance
    esr:float=.020
    cd:float=0.
    rd:float=.33
    capscale:float=1.
    lisscale:float=1.
    bankres:float=1.
    bankesl:float=1.
    cscale:float=1.
    chf:float=.22 # uF effective at bus bias
    rhf:float=.010 # ohm series including optional damping
    cf_esl2:float=0. # nH optional small parallel HF branch enabled when >0
def response(vin,p,f=F):
    s=2j*np.pi*f
    zport=50+1/(s*.1e-6)
    lisn=parallel(.01+s*50e-6*p.lisscale,zport)
    # 2 identical 50-ohm/50-uH AMNs, no displacement path from DUT to chassis.
    feed=2*lisn+.02+s*100e-9+.01
    bank=1/(.084*p.bankres+s*10e-9*p.bankesl+1/(s*100e-6*p.capscale))
    cleg={40:.54e-6,50:.43e-6,60:.35e-6}[vin]
    bank+=2/(.010*p.bankres+s*1e-9*p.bankesl+1/(s*cleg*p.capscale))
    if p.cd:
        bank+=1/(p.rd+.050+s*10e-9+1/(s*p.cd*1e-6))
    zbus=1/bank
    zL=parallel(p.dcr+s*p.L*1e-6,1/(s*p.cp*1e-12)) if p.L else 0
    zpa=feed
    if p.C:
        zpa=parallel(feed,p.esr+s*p.esl*1e-9+1/(s*p.C*p.cscale*1e-6))
    if p.cf_esl2:
        zpa=parallel(zpa,p.rhf+s*p.cf_esl2*1e-9+1/(s*p.chf*1e-6))
    return zbus/(zbus+zL+zpa)*zpa/feed*lisn*50/zport
def rawload(path):
    head,raw=path.read_bytes().split(b'Binary:\n',1)
    n=int(head.split(b'No. Variables:')[1].splitlines()[0])
    count=int(head.split(b'No. Points:')[1].splitlines()[0])
    return np.frombuffer(raw,'<f8').reshape((count,n))
def spectrum(vin, runs_dir=HERE/'runs'):
    arr=rawload(runs_dir/f'bridge_{vin}'/'ports.raw')
    t,x=arr[:,0],arr[:,1]
    # All stages sampled at <=1.25 ns. Interpolate onto a 1.25 ns grid.
    # Average ten full bridge periods coherently, calculate harmonic bins to 30 MHz.
    # Independent low-pass/2x decimation check guards visible-band aliasing.
    t_end=round(t[-1]/1e-5)*1e-5; t0=t_end-100e-6
    if abs(t[-1]-t_end)>2e-9 or t[0]>t0+1e-9:raise ValueError((t[0],t[-1],t0,t_end))
    grid=t0+np.arange(80000)*1.25e-9
    sampled=np.interp(grid,t,x).reshape(10,8000)
    def harm(v):
        return np.sqrt(2)*np.abs(np.fft.rfft(v)/len(v))[1:307]
    wave=sampled.mean(axis=0)
    rms=harm(wave);first=harm(sampled[:5].mean(axis=0));last=harm(sampled[5:].mean(axis=0))
    alt=harm(resample_poly(np.tile(wave,3),1,2)[4000:8000])
    return rms,{'line':vin,'end_us':t_end*1e6,'sample_max_ns':np.diff(t).max()*1e9,'dc_A':wave.mean(),'first_to_last_200k_db':level(last[1])-level(first[1]),'antialias_max_db_for_lines_above_1mA':np.abs(level(alt)-level(rms))[rms>.001].max(),'J2_mean_V':np.mean(np.interp(grid,t,arr[:,4]))}
def approx(vin):
    duty={40:.905,50:.717,60:.591}[vin];t=np.arange(8000)/8000;u=(2*t)%1
    i=(u<duty)*(1.78+(u/duty-.5)*({40:.65,50:1.,60:1.28}[vin]))
    return np.sqrt(2)*np.abs(np.fft.rfft(i)/len(i))[1:307]
def emit_csv(p,rows):
    with p.open('w') as f:
        out=csv.DictWriter(f,fieldnames=rows[0]);out.writeheader();out.writerows(rows)
def summary(v,p,i):
    g=response(v,p); base=response(v,replace(p,L=0,C=0,cd=0,cf_esl2=0));out=level(i*g); std=limit(F);k=np.flatnonzero(BAND)[np.argmin((std-out)[BAND])]
    return {'Vin':v,'worst_Hz':F[k],'level_dBuV':out[k],'limit_dBuV':std[k],'margin_dB':std[k]-out[k],'200k_dBuV':out[1],'200k_atten_dB':level(base[1])-level(g[1]),'worst_atten_dB':level(base[k])-level(g[k])}
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preview',action='store_true');args=a.parse_args()
    currents={v:(approx(v) if args.preview else spectrum(v)[0]) for v in VIN}
    out=HERE/('preview' if args.preview else 'results');out.mkdir(exist_ok=True)
    if not args.preview: emit_csv(out/'acquisition.csv',[spectrum(v)[1] for v in VIN])
    rows=[]
    for l in (0.,2.2,4.7,6.8,10.,15.,22.):
        for c in (0.,2.2,4.7,6.8,10.,15.,22.):
            for d in (0.,47.):
                for v in VIN:
                    p=Values(L=l,C=c,cd=d)
                    rows.append(dict(LuH=l,CuF=c,CduF=d,**summary(v,p,currents[v])))
    emit_csv(out/'candidate_screen.csv',rows)
    for l,c in [(0,0),(4.7,0),(4.7,4.7),(4.7,10),(6.8,10),(10,4.7),(10,10),(15,10),(10,15),(15,15),(22,10)]:
        print(l,c, ' '.join(f'{v}: {summary(v,Values(L=l,C=c),currents[v])["margin_dB"]:.2f} dB at {summary(v,Values(L=l,C=c),currents[v])["worst_Hz"]/1000:.0f}k' for v in VIN))
