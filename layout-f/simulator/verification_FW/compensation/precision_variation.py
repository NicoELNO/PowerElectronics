"""Reclose the measured precision return at both tolerances of CP2, with a direct ngspice witness."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import numpy as np
from phase_band import HERE,FAMILIES,FIXED_FAMILIES,device_model,gain_range,exact_scaled,crossovers,write
from routing import value


def traces(folder):
    results=[]
    for label in (1,2,*device_model.TEMPERATURE.values()):
        tile=folder/str(label)
        p=np.loadtxt(tile/"response.dat");z=p[:,1]+1j*p[:,2]
        results.append(z)
        if label==1:led=np.loadtxt(tile/"op.dat").reshape(-1)[1]*1000
    a,b=results[:2]
    return p[:,0],np.array([a,*[exact_scaled(a,b,u) for u in gain_range(led)],*results[2:]])


def part(text,name):
    return value(re.search(rf"(?m)^{name} \S+ \S+ (\S+)",text)[1])


def ratio(circuit,f,nF):
    s=2j*np.pi*f
    ri=part(circuit,"Racc_int");rl=part(circuit,"Racc_leak") if re.search(r"(?m)^Racc_leak ",circuit) else np.inf
    cp=part(circuit,"Cacc_int")
    rp=part(circuit,"Racc_pole");pole=part(circuit,"Cacc_pole");gm=float(re.search(r"(?m)^Gacc \S+ \S+ \S+ \S+ (\S+)",circuit)[1])
    a=gm*rp/(1+s*rp*pole)
    def tf(c):
        z=1/(1/rl+s*c)
        return a/(1+a*ri/(ri+z))
    return tf(nF*1e-9)/tf(cp)


def direct(a,out,source,f,fast,expected,nF):
    out.mkdir(exist_ok=True,parents=True)
    circuit=(source/"case.cir").read_text()
    circuit,n=re.subn(r"(?m)^(Cacc_int \S+ \S+) \S+",lambda m:m[1]+f" {nF:.12g}n",circuit)
    assert n==1
    (out/"case.cir").write_text(circuit)
    for file in ("TL431_vendor.lib",".spiceinit","spice.rc"):shutil.copyfile(source/file,out/file)
    subprocess.run([str(a.ngspice.resolve()),"-b","-o","native.log","case.cir"],cwd=out,check=True,timeout=15,stdout=subprocess.DEVNULL)
    z=np.loadtxt(out/"response.dat")
    exact=(z[:,1]+1j*z[:,2]-fast)/(1+fast)
    pm,fc,_=crossovers(f,exact[None])[0]
    pm0,fc0,_=crossovers(f,expected[None])[0]
    if abs(pm-pm0)>.015 or abs(fc-fc0)>.002:raise ValueError((out,pm,pm0,fc,fc0))
    return dict(CP2_nF=nF,native_slow_PM_deg=pm,native_slow_crossover_Hz=fc,
                delta_PM_deg=pm-pm0,delta_crossover_Hz=fc-fc0)


def main(a):
    p=a.work.resolve()/a.population
    root=HERE/"phase_band"/a.population
    rows=[];verified=[]
    for kind in ("nominal","upper_reference"):
        for folder in sorted((p/kind).glob("*_filtered_both")):
            family,v=folder.name[:-len("V_filtered_both")].rsplit("_",1)
            f,combined=traces(folder)
            _,fast=traces(folder.with_name(folder.name.removesuffix("both")+"fast"))
            slow=(combined-fast)/(1+fast)
            circuit=(folder/"25/case.cir").read_text()
            for mult in (1-a.tolerance,1,1+a.tolerance):
                nF=100*mult
                corrected=slow*ratio(circuit,f,nF)
                crossings=crossovers(f,corrected)
                if len(crossings)!=len(corrected):raise ValueError("Multiple outer unity crossings")
                for pm,fc,j in crossings:
                    rows.append(dict(input_V=int(v),load_A=1.5 if family in ("minimum","weak_light","light_typical") else 5,
                                     family=family,model=kind,optical_response=(FAMILIES+FIXED_FAMILIES)[j],CP2_nF=nF,
                                     slow_fc_Hz=fc,slow_PM_deg=pm))
                if v=="50" and family=="nominal" and mult!=1:
                    path=root/"precision_native"/kind/f"{nF:.1f}nF"
                    result=direct(a,path,folder/"25",f,fast[11],corrected[11],nF)
                    verified.append(dict(model=kind,input_V=50,load_A=5,**result))
    if len(rows)!=1350:raise ValueError(("Missing native operating points",len(rows)))
    write(root/"precision_CP2_tolerance.csv",rows)
    write(root/"precision_CP2_direct.csv",verified)
    bounds=[]
    for v in (40,50,60):
        data=[r for r in rows if r["input_V"]==v]
        for key in ("slow_PM_deg","slow_fc_Hz"):
            for name,fn in (("minimum",min),("maximum",max)):
                bounds.append(dict(endpoint=name,metric=key,**fn(data,key=lambda x:x[key])))
    write(root/"precision_CP2_bounds.csv",bounds)
    print(min(x["slow_PM_deg"] for x in rows),max(x["slow_PM_deg"] for x in rows),
          min(x["slow_fc_Hz"] for x in rows),max(x["slow_fc_Hz"] for x in rows))


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    q.add_argument("--ngspice",type=Path,required=True);q.add_argument("--work",type=Path,required=True)
    q.add_argument("--population",required=True);q.add_argument("--tolerance",type=float,default=.013)
    main(q.parse_args())
