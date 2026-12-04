"""Independent frequency-domain cross-check using Coilcraft Document 267, pp. 1–2.
Input harmonic RMS originates in actual 100 kHz ngspice Layout E bridge runs.
Run after emi/acquire.py. Values at three clock settings reuse the nominal harmonic amplitudes.
"""
import csv
import argparse
import itertools
from pathlib import Path
import sys
import numpy as np
P = Path(__file__).resolve().parent
sys.path.insert(0,str(P/"emi"))
from screen import F, VIN, spectrum, limit, level

# R1, R2hot incl allocated interconnect, C, k1, k2, k3, k4, k5. Unit conversions per doc 267.
MODEL = {4.7:(11,.00738+.003,16e-12,1e-6,.531,4.7,.0888,1e-6),
         6.8:(18,.01152+.003,18e-12,1e-6,.722,6.8,.127,1e-6),
         10:(15,.01916+.003,18e-12,1e-6,1.16,10,.096,1e-6)}
def vendor(f, name, Lscale, Cscale):
    s=2j*np.pi*f
    r1,r2,C,k1,k2,k3,k4,k5=MODEL[name]
    L=(k3-k4*np.log(k5*f))*1e-6*Lscale
    return r2+1/(1/(k2*np.sqrt(f))+1/(r1+1/(s*C*Cscale))+1/(k1*np.sqrt(f)+s*L))

def get_harmonics():
    out=P/"emi"/"results"/"source_rms_A.csv"
    if out.exists():
        a=np.loadtxt(out,delimiter=',',skiprows=1)
        return a[:,1:].T
    return np.array([spectrum(v)[0] for v in VIN])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lisn-arm-ohm',type=float,default=.01,help='RF equivalent arm only')
    args=parser.parse_args()
    current=get_harmonics()
    rows=[]
    for l,n,c in itertools.product((4.7,6.8,10),(1,2,3),(10,15,22)):
        C=n*c
        # Independently vary component values. Film per-can path 5–40 nH plus shared 0–3 nH.
        # Uniform corner extrema of identical parallel film cans conservatively preserve endpoint spread.
        for mode in ('nominal','stress'):
            corners = ([(1,1,1,.02,12,1,1,1,1,1)] if mode=='nominal' else
                 itertools.product((.98,1,1.02),(.8,1.2),(.9,1.1),(.005,.04),(5,40),(.8,1.2),(.5,1.3),(.7,1.3),(.65,1.5),(0,3)))
            best={v:(1e99,0,0,0) for v in VIN}
            for clk, lm, cm, rfc, les, bc, br, bl, cs, route in corners:
                f=F*clk;s=2j*np.pi*f
                zm=50+1/(s*1e-7)
                lis=1/(1/(args.lisn_arm_ohm+s*50e-6)+1/zm)
                feed=2*lis+.03+s*100e-9
                zpa=1/(1/feed+1/(rfc/n+s*(les/n+route)*1e-9+1/(s*C*cm*1e-6)))
                zL=vendor(f,l,lm,cs); limits=limit(f)
                band=(f>=150000)&(f<=30e6)
                for j,v in enumerate(VIN):
                    zbus=1/(1/(.084*br+s*10e-9*bl+1/(s*100e-6*bc))+2/(.01*br+s*1e-9*bl+1/(s*{40:.54,50:.43,60:.35}[v]*1e-6*bc)))
                    h=zbus/(zbus+zpa+zL)*zpa/feed*lis*50/zm
                    volts=level(current[j]*h); m=np.where(band,limits-volts,np.inf); k=int(np.argmin(m))
                    if m[k]<best[v][0]:best[v]=(m[k],f[k],volts[k],clk)
            for v,(margin,freq,volts,clk) in best.items():
                rows.append(dict(LuH=l,C_each_uF=c,cap_count=n,Vin=v,mode=mode,margin_dB=margin,f_Hz=freq,emission_dBuV=volts,clock_scale=clk))
    name="vendor_check.csv" if args.lisn_arm_ohm==.01 else "vendor_lisn_5ohm_check.csv"
    with (P/name).open("w") as file:
        w=csv.DictWriter(file,fieldnames=rows[0]);w.writeheader();w.writerows(rows)

if __name__=="__main__":
    main()
