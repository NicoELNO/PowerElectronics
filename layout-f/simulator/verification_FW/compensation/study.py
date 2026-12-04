"""Screen physical Type II R/C values using the routed sampled-state ngspice circuits."""
import argparse
import csv
import re
import shutil
import subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np

HERE=Path(__file__).resolve().parent

def metrics(f,z):
    p=np.unwrap(np.angle(z))*180/np.pi
    p-=360*round((p[0]+90)/360)
    g=20*np.log10(abs(z))
    k=np.flatnonzero(np.diff(np.signbit(g)))
    if not len(k):raise ValueError("No crossover.")
    crossings=[]
    for i in k:
        u=-g[i]/(g[i+1]-g[i])
        crossings.append((f[i]*(f[i+1]/f[i])**u,180+p[i]+u*(p[i+1]-p[i])))
    return min(crossings,key=lambda x:x[1])

def write(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.DictWriter(file,rows[0]);w.writeheader();w.writerows(rows)

def run(a,tag,R,C,scale=1):
    path=a.work/f"R{R}_C{C}"/tag;path.mkdir(parents=True,exist_ok=True)
    for name in ("TL431_vendor.lib",".spiceinit","spice.rc"):
        if (a.seeds/name).is_file():shutil.copyfile(a.seeds/name,path/name)
    base=(a.seeds/(tag+".cir")).read_text()
    for part,mult in (("Rlead",R/82.),("Cf1",C/8.2)):
        base,n=re.subn(r"^("+part+r"\s+\S+\s+\S+\s+)(\S+)",lambda m:m[1]+f"{float(m[2])*mult:.13g}",base,flags=re.M|re.I)
        assert n==1,part
    base=re.sub(r'^wrdata\s+\S+\s+.*$',r'wrdata response.dat -v(vcommand)/v(drive)',base,flags=re.M)
    (path/"case.cir").write_text(base)
    cmd=[str(a.ngspice),"-b","-o","run.log","case.cir"]
    subprocess.run(cmd,cwd=path,capture_output=True,check=True)
    vals=np.loadtxt(path/"response.dat");z=vals[:,1]+1j*vals[:,2]
    return vals[:,0],z

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--ngspice",required=True,type=Path)
    p.add_argument("--seeds",type=Path,default=HERE/"seeds");p.add_argument("--work",required=True,type=Path);p.add_argument("--workers",type=int,default=3)
    p.add_argument("--selected",nargs=2,type=float,metavar=("RF7_KOHM","CF1_NF"))
    a=p.parse_args();a.ngspice=a.ngspice.resolve();a.work=a.work.resolve();a.seeds=a.seeds.resolve()
    a.work.mkdir(parents=True,exist_ok=True)
    if a.selected:
        results=[];curves=[]
        cases=[(family,v,R,C) for family in ("nominal","minimum","light_typical","weak_rated","weak_light") for v in (40,50,60) for R,C in ((82,8.2),tuple(a.selected))]
        def all_loops(spec):
            family,v,R,C=spec;prefix=f"{family}_{v}V_filtered_"
            f,fast=run(a,prefix+"fast",R,C);f2,both=run(a,prefix+"both",R,C);assert np.array_equal(f,f2)
            slow=(both-fast)/(1+fast);fc,pm=metrics(f,fast);sf,sm=metrics(f,slow)
            row=dict(family=family,line_V=v,RF7_kohm=R,CF1_nF=C,fast_crossover_Hz=fc,fast_PM_deg=pm,slow_crossover_Hz=sf,slow_PM_deg=sm)
            curve=[dict(family=family,line_V=v,RF7_kohm=R,CF1_nF=C,Hz=x,fast_dB=20*np.log10(abs(y)),fast_deg=np.angle(y,deg=True),slow_dB=20*np.log10(abs(z)),slow_deg=np.angle(z,deg=True)) for x,y,z in zip(f[::5],fast[::5],slow[::5])]
            return row,curve
        with ThreadPoolExecutor(a.workers) as pool:
            for record,sample in pool.map(all_loops,cases):results.append(record);curves.extend(sample)
        write(HERE/"candidate_loops.csv",results);write(HERE/"candidate_bode.csv",curves)
    else:
        cases=[(r,c) for r in (62.,68.,71.5,75.,78.7,82.,86.6,91.) for c in (2.2,2.7,3.3,3.9,4.7,5.6,6.8,8.2)]
        def screen(rc):
            r,c=rc;fn,pn=metrics(*run(a,"nominal_50V_filtered_fast",r,c));fw,pw=metrics(*run(a,"minimum_40V_filtered_fast",r,c))
            return dict(RF7_kohm=r,CF1_nF=c,nominal_Hz=fn,nominal_PM=pn,directed_40V_Hz=fw,directed_40V_PM=pw)
        with ThreadPoolExecutor(a.workers) as pool:records=list(pool.map(screen,cases))
        write(HERE/"candidate_screen.csv",records)
        for r in sorted((r for r in records if r["directed_40V_PM"]>=45.3),key=lambda r:abs(r["nominal_PM"]-70))[:12]:print(r,flush=True)

if __name__=="__main__":main()
