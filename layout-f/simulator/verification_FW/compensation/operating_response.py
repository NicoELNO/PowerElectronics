"""Replay native fast- and combined-loop cases on a selected physical population."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import numpy as np
from phase_band import HERE, FAMILIES, FIXED_FAMILIES, device_model, write, crossovers, fix_j2_bias, fixed_trim, precision_cap, stamp_trim
from optical_ac import gain_range, exact_scaled


def circuits(circuit, args, model, command=None, nominal=False):
    circuit=precision_cap(circuit,args.precision_nf)
    if args.rp1_ohm:
        circuit=re.sub(r"(?m)^(Racc_top acout accp )\S+",lambda m:m[1]+f"{args.rp1_ohm:.15g}",circuit)
    if args.precision_nf!=10:
        circuit,n=re.subn(r"(?m)^(ac dec \d+) 10 ",r"\1 .2 ",circuit)
        assert n==1
    if nominal and args.nominal_pole_hz:
        circuit,n=re.subn(r"(?m)^(Copto opto 0 )\S+",lambda m:m[1]+f"{1/(2*np.pi*1000*args.nominal_pole_hz):.14g}",circuit)
        assert n==1
    if command is not None:
        circuit,n=re.subn(r"(Bdcservo servov 0 V=12\+20\*\(V\(vcommand\)-)[\d.]+",lambda m:m[1]+f"{command:.12g}",circuit)
        assert n==1
    if args.j2_dc is not None:circuit=fix_j2_bias(circuit,args.j2_dc)
    if args.led_shift:
        circuit,n=re.subn(r"(?m)^(Dled ledp) fbk OPTOLED$",r"\1 ledshift OPTOLED"+f"\nVledshift ledshift fbk {args.led_shift:.12g}",circuit)
        assert n==1
    r7,cf1,pair,cf2=args.network
    for symbol,mult in (("Rlead",r7/82),("Cf1",cf1/8.2),("Rf4",pair/1000),
                       ("Rdown",pair/1000),("Cf2",cf2/470)):
        circuit,n=re.subn(rf"(?m)^({symbol} \S+ \S+ )(\S+)",lambda m:m[1]+f"{float(m[2])*mult:.13g}",circuit)
        assert n==1,symbol
    for place,first,second,parts in (("pri","vcommand","0",args.shelf),("sec","out","fbref",args.feedforward)):
        for i,(r,c) in enumerate(parts):
            name=f"{place}_{i}"
            circuit=circuit.replace("\n.control",f"\nR{name} {first} {name} {r:.13g}\nC{name} {name} {second} {c*1e-9:.13g}\n.control")
    if args.extra:circuit=circuit.replace("\n.control","\n"+args.extra.read_text()+"\n.control")
    if model=="2":
        l=next(x for x in circuit.splitlines() if x.startswith("Bopto0 "))
        circuit=circuit.replace(l,l.replace("Bopto0 opto0","Braw oraw")+"\nCstep oraw gac 1\nRstep gac 0 1G\nBopto0 opto0 0 V=V(oraw)+V(gac)")
    elif model!="1":
        circuit=device_model.install(circuit,model)
    bias_probes=" v(out) v(acservo)" if args.j2_dc is not None else " v(out)"
    circuit=circuit.replace("\nop\n","\nop\nset wr_singlescale\nset numdgt=12\nwrdata op.dat i(vledsense) v(vcommand) v(fbk) v(opto)"+bias_probes+"\n")
    return re.sub(r"(?m)^wrdata (?:weak|minimum|light|nominal).*", "wrdata response.dat -v(vcommand)/v(drive)",circuit)


def measured(folder,args,spec,seed,command=None,stage_op=None):
    ctr=spec; cur=device_model.load_curves(); anchors=device_model.anchors()
    temperatures=list(device_model.TEMPERATURE.values())
    curves=[];operating=[]; paths=[]
    for name in ("1","2",*temperatures):
        tile=folder/str(name);tile.mkdir(exist_ok=True,parents=True)
        dev=name if isinstance(name,str) else device_model.sample(cur,ctr,anchors[ctr],name)
        nominal=seed.name.startswith(("nominal","light_typical"))
        circuit=circuits(seed.read_text(),args,dev,command,nominal)
        basec=circuit
        if stage_op is not None and args.j2_dc is not None:
            prev=stage_op[0 if isinstance(name,str) else temperatures.index(name)+8]
            circuit=stamp_trim(circuit,prev[5])
        tl431=args.tl431 or HERE/"seeds/TL431_vendor.lib"
        sha=hashlib.sha256(circuit.encode()+tl431.read_bytes()).hexdigest()
        if not (tile/"digest").is_file() or (tile/"digest").read_text()!=sha:
            for fn in (".spiceinit","spice.rc"):shutil.copyfile(HERE/"seeds"/fn,tile/fn)
            shutil.copyfile(tl431,tile/"TL431_vendor.lib")
            (tile/"case.cir").write_text(circuit)
            job=[args.ngspice,"-b","-o","run.log","case.cir"]
            try:subprocess.run(job,cwd=tile,check=True,timeout=8,stdout=subprocess.DEVNULL)
            except (subprocess.TimeoutExpired,subprocess.CalledProcessError):
                if args.j2_dc is None:raise
                direct=fixed_trim(basec,tile,args.ngspice)
                (tile/"case.cir").write_text(direct)
                subprocess.run(job,cwd=tile,check=True,timeout=15,stdout=subprocess.DEVNULL)
            x=np.loadtxt(tile/"response.dat");assert x[0,0]<=10.001 and x[-1,0]>97000
            (tile/"digest").write_text(sha)
        x=np.loadtxt(tile/"response.dat");f=x[:,0]
        curves.append(x[:,1]+1j*x[:,2])
        op=np.loadtxt(tile/"op.dat").reshape(-1)[1:]
        assert len(op) in (5,6)
        if args.j2_dc is not None:
            target=float(re.search(r"Bdcservo trimdc 0 V=2.5\+2000\*\(v\(vcommand\)-([\d.]+)\)",basec)[1])
            def valid(x):return x[0]>0 and abs(x[4]-args.j2_dc)<1e-5 and abs(x[1]-target)<.001 and .05<x[5]<args.j2_dc-.05
            if not valid(op):
                direct=fixed_trim(basec,tile,args.ngspice)
                (tile/"case.cir").write_text(direct)
                subprocess.run([args.ngspice,"-b","-o","run.log","case.cir"],cwd=tile,check=True,stdout=subprocess.DEVNULL)
                x=np.loadtxt(tile/"response.dat");curves[-1]=x[:,1]+1j*x[:,2]
                op=np.loadtxt(tile/"op.dat").reshape(-1)[1:]
                if not valid(op):raise RuntimeError(("Physical DC trim fails",tile,op,target))
            if stage_op is None and "Bdcservo trimdc" in (tile/"case.cir").read_text():
                # The DC servo's finite low-frequency response would contaminate
                # the outer-loop return when subtracted from the combined return.
                locked=stamp_trim(basec,op[5])
                (tile/"case.cir").write_text(locked)
                subprocess.run([args.ngspice,"-b","-o","run.log","case.cir"],cwd=tile,check=True,timeout=15,stdout=subprocess.DEVNULL)
                x=np.loadtxt(tile/"response.dat");curves[-1]=x[:,1]+1j*x[:,2]
                op=np.loadtxt(tile/"op.dat").reshape(-1)[1:]
                if not valid(op):raise RuntimeError(("Fixed DC trim fails",tile,op,target))
            if stage_op is not None and abs(op[0]-prev[0])>1e-7:raise ValueError(("Nested return bias mismatch",tile,op,prev))
        if op[0]<=0:raise ValueError(("Inactive LED in the regulated bias fixture",tile,op))
        sha=hashlib.sha256((tile/"case.cir").read_text().encode()+tl431.read_bytes()).hexdigest()
        operating.append(op)
        paths.append(sha)
    gs=gain_range(operating[0][0]*1e3)
    return f,np.array([curves[0],*[exact_scaled(curves[0],curves[1],g) for g in gs],*curves[2:]]),[operating[0]]*8+operating[2:],[paths[0]]*8+paths[2:]


def main(args):
    args.ngspice=str(args.ngspice.resolve())
    work=args.work.resolve()/args.output;out=HERE/"phase_band"/args.output
    rows=[];bode=[];controls=[]
    names=FAMILIES+FIXED_FAMILIES
    cmds={}
    if args.switched_bias:
        with args.switched_bias.open() as file:
            for r in csv.DictReader(file):
                if r["plant_bias_source"].startswith("switched_"):
                    cmds[int(float(r["vin"])),float(r["load_A"])]=float(r["command_V"])
    for family,ctr in (("nominal",.9),("weak_light",.4),("weak_rated",.4),("light_typical",.9),("minimum",1.6)):
        for v in (40,50,60):
            load=1.5 if family in ("minimum","weak_light","light_typical") else 5
            cmd=cmds.get((v,load))
            stages=[]
            previous_op=None
            for stage in ("fast","both"):
                tag=f"{family}_{v}V_filtered_{stage}"
                seed=args.seed_dir/(tag+".cir")
                actual=float(re.search(r"Bopto0[^\n]*I\(Vledsense\)\*([\d.]+)",seed.read_text())[1])
                assert abs(actual-ctr)<1e-8,(tag,actual,ctr)
                f,h,op,hashes=measured(work/tag,args,ctr,seed,cmd,previous_op)
                previous_op=op
                stages.append(h)
            fast,total=stages;slow=(total-fast)/(1+fast)
            ac={key:{j:(pm,fc) for pm,fc,j in crossovers(f,z)} for key,z in (("fast",fast),("slow",slow),("both",total))}
            for j,label in enumerate(names):
                led,vce,vka,optic=op[j][:4];ic=optic*np.tanh(vce/.15)
                rows.append(dict(family=family,input_V=v,load_A=load,J2_DC_V=op[j][4],
                    slow_trim_DC_V=op[j][5] if len(op[j])==6 else "",command_target_V=cmd or "",
                    optical_specimen=label,dc_CTR_anchor=ctr,LED_mA=led*1e3,collector_mA=ic*1e3,VCE_V=vce,TL431_VKA_V=vka,
                    fast_PM_deg=ac["fast"][j][0],fast_crossover_Hz=ac["fast"][j][1],
                    slow_PM_deg=ac["slow"][j][0],slow_crossover_Hz=ac["slow"][j][1],
                    combined_PM_deg=ac["both"][j][0],combined_crossover_Hz=ac["both"][j][1],
                    seed=seed.name,source_sha256=hashes[j]))
                if family in ("nominal","minimum") and j in (0,11):
                    for ix in range(0,len(f),6):
                        bode.append(dict(family=family,input_V=v,optical_specimen=label,Hz=f[ix],
                           fast_dB=20*np.log10(abs(fast[j,ix])),fast_deg=np.angle(fast[j,ix],deg=True),
                           slow_dB=20*np.log10(abs(slow[j,ix])),slow_deg=np.angle(slow[j,ix],deg=True)))
    write(out/"native_loops_and_bias.csv",rows);write(out/"native_bode.csv",bode)
    for v in (40,50,60):
        native=[r for r in rows if r["input_V"]==v]
        for criterion in ("fast_PM_deg","slow_PM_deg"):
            for label,fun in (("minimum",min),("maximum",max)):
                controls.append(dict(endpoint=label,criterion=criterion,**fun(native,key=lambda r:r[criterion])))
    write(out/"native_control_limits.csv",controls)
    for v in (40,50,60):
        sub=[r for r in rows if r["input_V"]==v and r["family"]=="nominal" and r["optical_specimen"] in ("constant CTR","Fixed device, 25 C")]
        print(v,[(r["optical_specimen"],r["fast_PM_deg"],r["fast_crossover_Hz"]) for r in sub],flush=True)
    print("Physical directed limits",min(r["fast_PM_deg"] for r in rows),max(r["fast_PM_deg"] for r in rows))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ngspice",type=Path,required=True);p.add_argument("--work",type=Path,required=True)
    p.add_argument("--seed-dir",type=Path,default=HERE/"seeds",help="Power/return circuits from studies.py injection on the selected extracted geometry")
    p.add_argument("--network",nargs=4,type=float,required=True)
    p.add_argument("--shelf",nargs=2,type=float,action="append",default=[])
    p.add_argument("--feedforward",nargs=2,type=float,action="append",default=[])
    p.add_argument("--output",required=True)
    p.add_argument("--extra",type=Path)
    p.add_argument("--j2-dc",type=float)
    p.add_argument("--tl431",type=Path,help="Use this native TL431 model for both stages and all operating points")
    p.add_argument("--led-shift",type=float,default=0,help="Additional physical LED forward voltage, V")
    p.add_argument("--switched-bias",type=Path,help="CSV with the switched power stage's command versus line and load")
    p.add_argument("--precision-nf",type=float,default=10)
    p.add_argument("--nominal-pole-hz",type=float,help="Matched nominal optical pole for typical CTR; adverse 5 kHz seeds remain separate")
    p.add_argument("--rp1-ohm",type=float,default=37999.5,help="Frozen secondary precision trim divider")
    main(p.parse_args())
