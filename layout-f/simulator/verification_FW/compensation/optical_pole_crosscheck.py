"""Reconcile the 10 kHz AC convention and 16 kHz switched nominal optical pole."""
import argparse
import re
import shutil
import subprocess
from pathlib import Path
import numpy as np
from study import HERE,metrics,write

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--ngspice",type=Path,required=True)
    p.add_argument("--seed",type=Path,default=HERE/"seeds");a=p.parse_args()
    exe=a.ngspice.resolve();seeds=a.seed.resolve();rows=[]
    for v in (40,50,60):
        for pole in (10000,16000):
            stages={}
            for stage in ("fast","both"):
                name=f"nominal_{v}V_filtered_{stage}";dst=HERE/"pole_cases"/f"{v}_{pole}_{stage}";dst.mkdir(parents=True,exist_ok=True)
                s=(seeds/(name+".cir")).read_text()
                s,n=re.subn(r"^Copto\s+\S+\s+\S+\s+\S+",f"Copto opto 0 {1/(2*np.pi*1000*pole):.13g}",s,flags=re.M);assert n==1
                s=re.sub(r"^wrdata .*$","wrdata response.dat -v(vcommand)/v(drive)",s,flags=re.M)
                for f in seeds.iterdir():
                    if f.suffix==".lib" or f.name in (".spiceinit","spice.rc"):shutil.copyfile(f,dst/f.name)
                (dst/"case.cir").write_text(s);subprocess.run([str(exe),"-b","-o","run.log","case.cir"],cwd=dst,check=True,stdout=subprocess.DEVNULL)
                data=np.loadtxt(dst/"response.dat");freq=data[:,0];stages[stage]=data[:,1]+1j*data[:,2]
            for name,t in (("fast Type II",stages["fast"]),("combined command return",stages["both"]),("precision with fast closed",(stages["both"]-stages["fast"])/(1+stages["fast"]))):
                fc,pm=metrics(freq,t);rows.append(dict(line_V=v,load_A=5,CTR=.9,opto_pole_Hz=pole,loop=name,crossover_Hz=fc,phase_margin_deg=pm))
    write(HERE/"nominal_pole_crosscheck.csv",rows)
    print([r for r in rows if r["line_V"]==50],flush=True)

if __name__=="__main__":main()
