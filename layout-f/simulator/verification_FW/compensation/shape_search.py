"""Screen E-series values of the physical RF7/CF1 series branch against both PM bounds."""
import argparse
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import numpy as np
from phase_band import HERE,FREQ,load_fixture,read,write,device_model
from optical_ac import native, gain_range, exact_scaled

ANCHORS=((68.,4.7),(27.,15.),(150.,2.2))
ROWS={7,13,20,32,49,60,73,165,199,203,218,223,227}


def interpolate_admittance(Y,anchors,responses):
    a,b,c=anchors
    h0,h1,h2=responses
    p=(Y-a)*(b-c)*(h1-h0)
    q=(Y-c)*(b-a)*(h1-h2)
    return (q*h0-p*h2)/(q-p)


def screen(args):
    work=args.work.resolve()
    cache=work/"plant"
    pair,shunt=args.pair,args.cf2
    bases=[load_fixture(work,str(args.ngspice.resolve()),(r,c,pair,shunt),args.fixed_samples) for r,c in ANCHORS]
    samples=[]
    freq=FREQ[(FREQ>=65)&(FREQ<9000)][::3]
    w=2j*np.pi*freq
    for osc in (196000,200000,204000):
        f=np.load(cache/f"{osc}_Hz.npy")
        meta=read(cache/f"{osc}_cases.csv")
        power=np.memmap(cache/f"{osc}_plant.c64",mode="r",dtype=np.complex64,shape=(len(meta),len(f)))
        for i,row in enumerate(meta):
            if row["network"]!="final_6.8uH_30uF" or int(row["case_index"]) not in ROWS:continue
            gain=float(row["gain_factor"]); center=1.25+100/610
            bias=center+gain*(float(row["bias"])-center)
            lo=np.floor(bias/.05)*.05
            hi=lo+.05
            fraction=(bias-lo)/.05
            spec=(float(row["ctr"]),float(row["pole_Hz"]),int(row["ac_stack"]),int(row["lead_tolerance_sign"]),2)
            p=power[i];power_stage=-(np.interp(freq,f,p.real)+1j*np.interp(freq,f,p.imag))*np.exp(-w*400e-9)/gain
            use=np.searchsorted(FREQ,freq)
            # RF7/CF1 present one two-terminal admittance. The linear network's
            # response is fractional-linear in it, at fixed DC bias and optical model.
            low=[base(*spec,round(lo,3))[:,use] for base in bases]
            high=[base(*spec,round(hi,3))[:,use] for base in bases]
            resist=1.01 if spec[2] else 1
            cap=.95 if spec[2] else 1
            ya=[1/(r*1e3*resist +1/(w*c*1e-9*cap)) for r,c in ANCHORS]
            samples.append((row,power_stage,lo,hi,fraction,low,high,resist,cap,ya))
    assert len(samples)==len(ROWS)
    fixture=SimpleNamespace(work=work/"nominal_search",ngspice=str(args.ngspice.resolve()))
    def endpoint(family,line):
        anchors=[]
        for r,c in ANCHORS:
            params=(r,c,pair,shunt)
            nf,h1,op,path=native(fixture,family,line,"fast",params)
            _,h2,_,_=native(fixture,family,line,"fast",params,2)
            slopes=gain_range(op["actual_led"]*1000)
            ix=(nf>=65)&(nf<9000)
            curves=[h1[ix],*[exact_scaled(h1[ix],h2[ix],g) for g in slopes]]
            if args.fixed_samples:
                # The physical sample's absolute scale stays fixed after its room anchor.
                sc=device_model.load_curves();dc=device_model.anchors()
                ctr=.9 if family=="nominal" else .4
                for temperature in device_model.TEMPERATURE.values():
                    folder=path/f"fixed_{temperature}";folder.mkdir(exist_ok=True)
                    original=(path/"case.cir").read_text()
                    deck=device_model.install(original,device_model.sample(sc,ctr,dc[ctr],temperature))
                    fp=folder/"case.cir"
                    if not fp.exists() or fp.read_text()!=deck or not (folder/"response.dat").is_file():
                        fp.write_text(deck)
                        for nm in (".spiceinit","spice.rc","TL431_vendor.lib"):shutil.copyfile(path/nm,folder/nm)
                        subprocess.run([fixture.ngspice,"-b","-o","run.log","case.cir"],cwd=folder,check=True,stdout=subprocess.DEVNULL)
                    values=np.loadtxt(folder/"response.dat")
                    curves.append((values[:,1]+1j*values[:,2])[ix])
            anchors.append(np.stack(curves))
        return nf[ix],anchors
    nf,nominal=endpoint("nominal",50)
    _,weak=endpoint("weak_light",40)
    nw=2j*np.pi*nf
    ny=[1/(r*1e3+1/(nw*c*1e-9)) for r,c in ANCHORS]
    rows=[]
    for r in (18,22,27,30,33,36,39,43,47,51,56,62,68,75,82,91,100):
        for c in (1.5,1.8,2.2,2.7,3.3,3.9,4.7,5.6,6.8,8.2,10,12,15,18,22):
            vals=[]
            for case,p,lo,hi,q,low,high,rm,cm,ya in samples:
                Y=1/(r*1e3*rm+1/(w*c*1e-9*cm))
                h=p*((1-q)*interpolate_admittance(Y,ya,low)+q*interpolate_admittance(Y,ya,high))
                db=20*np.log10(abs(h))
                k,j=np.where(np.diff(np.signbit(db),axis=1))
                if len(k)!=len(h):raise ValueError((r,c,len(k)))
                mix=-db[k,j]/(db[k,j+1]-db[k,j])
                ph=np.unwrap(np.angle(h),axis=1)*180/np.pi
                ph-=360*np.round((ph[:,0:1]+90)/360)
                vals.extend(180+ph[k,j]+mix*(ph[k,j+1]-ph[k,j]))
            def physical_range(anchors):
                curve=interpolate_admittance(1/(r*1e3+1/(nw*c*1e-9)),ny,anchors)
                ndb=20*np.log10(abs(curve));nk,nj=np.where(np.diff(np.signbit(ndb),axis=1))
                frac=-ndb[nk,nj]/(ndb[nk,nj+1]-ndb[nk,nj])
                ph=np.unwrap(np.angle(curve),axis=1)*180/np.pi
                return 180+ph[nk,nj]+frac*(ph[nk,nj+1]-ph[nk,nj])
            pm=physical_range(nominal)
            wpm=physical_range(weak)
            expected=15 if args.fixed_samples else 8
            if len(pm)!=expected or len(wpm)!=expected:continue
            vals.extend(wpm);vals.extend(pm)
            rows.append(dict(RF7_kohm=r,CF1_nF=c,RF4_RF5_ohm=pair,CF2_pF=shunt,
                             nominal_constant_PM=pm[0],nominal_room_slope_PM=pm[4],weak_light_min=min(wpm),
                             minimum_deg=min(vals),maximum_deg=max(vals),
                             band_headroom_deg=min(min(vals)-45,75-max(vals))))
    rows.sort(key=lambda r:r["band_headroom_deg"],reverse=True)
    suffix="_fixed" if args.fixed_samples else ""
    write(HERE/"phase_band"/f"shape_{pair:g}_{shunt:g}{suffix}.csv",rows)
    print(rows[:8],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work",required=True,type=Path)
    p.add_argument("--ngspice",required=True,type=Path)
    p.add_argument("--pair",required=True,type=float);p.add_argument("--cf2",default=470,type=float)
    p.add_argument("--fixed-samples",action="store_true")
    screen(p.parse_args())
