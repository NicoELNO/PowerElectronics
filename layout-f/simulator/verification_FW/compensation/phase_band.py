"""Verify the 45–75° fast-loop band with the native feedback circuit and sampled routed plant."""
import argparse
import csv
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(HERE.parent/"optocoupler"))
from optical_ac import gain_range, exact_scaled
sys.path.insert(0,str(HERE.parent/"optical_nonlinearity"))
import device_model

FREQ = np.geomspace(10,105500,1075)
FAMILIES = ("constant CTR", *[f"Vishay Fig. 9 curve {i}" for i in range(61,68)])
FIXED_FAMILIES=tuple(f"Fixed device, {t} C" for t in device_model.TEMPERATURE.values())


def read(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def write(path, rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="",encoding="utf-8") as file:
        writer=csv.DictWriter(file,rows[0]);writer.writeheader();writer.writerows(rows)


def fix_j2_bias(circuit,j2):
    """Bias J2 and the current command independently through the physical slow-loop trim resistor."""
    bias=float(re.search(r"Bdcservo servov 0 V=12\+20\*\(V\(vcommand\)-([\d.]+)\)",circuit)[1])
    revised,n=re.subn(r"(?m)^Bdcservo servov 0 [^\n]+\nLdcservo servov out [^\n]+",
             f"Vdcj2 out actest {j2:.12g}\n"
             f"Bdcservo trimdc 0 V=2.5+2000*(v(vcommand)-{bias:.12g})\n"
             f"Rdctrim trimdc acservo 10k\n.nodeset v(out)={j2:g} v(fbk)=5.8 v(fbref)=2.49 "
             f"v(vcommand)={bias:g} v(trimdc)=2.5 v(acservo)=2.5 v(opto)=.0009",circuit)
    revised,removed=re.subn(r"(?m)^Cac actest out \S+[^\n]*\n","",revised)
    if n!=1 or removed!=1 or "Racc_trim acservo fbref" not in revised:raise ValueError("Missing physical trim bias connection.")
    return revised


def stamp_trim(circuit,voltage):
    trial=re.sub(r"(?m)^(?:Bdcservo trimdc|Rdctrim trimdc|\.nodeset )[^\n]*\n","",circuit)
    trial,count=re.subn(r"(?m)^Cservoinj (\S+) acservo \S+[^\n]*$",lambda m:f"Vfixedtrim acservo {m[1]} {voltage:.14g}",trial)
    if count!=1:raise ValueError("Missing physical trim drive")
    return trial


def fixed_trim(circuit,folder,executable):
    """Solve the required physical precision trim directly when a SPICE bias servo misses."""
    bias=float(re.search(r"Bdcservo trimdc 0 V=2.5\+2000\*\(v\(vcommand\)-([\d.]+)\)",circuit)[1])
    j2=float(re.search(r"Vdcj2 out actest ([\d.]+)",circuit)[1])
    trial=stamp_trim(circuit,2.5)
    base=trial[:trial.index(".control")]
    lower,upper,step=.05,j2-.05,.04
    for k in range(2):
        test=base+f""".control
set wr_singlescale
set numdgt=12
dc Vfixedtrim {lower:.12g} {upper:.12g} {step:.12g}
wrdata trim_sweep.dat v(vcommand) v(out)
quit
.endc
.end
"""
        (folder/"trim_sweep.cir").write_text(test)
        subprocess.run([executable,"-b","-o","trim_sweep.log","trim_sweep.cir"],cwd=folder,
                       stdout=subprocess.DEVNULL,check=True)
        x=np.loadtxt(folder/"trim_sweep.dat")
        val=x[:,1]-bias
        indices=np.flatnonzero((val[:-1]>=0)&(val[1:]<=0)&(np.abs(x[:-1,2]-j2)<.00001))
        if not len(indices):raise ValueError(("Target current command unreachable in native DC sweep",folder,bias))
        i=indices[0];trim=x[i,0]+(x[i+1,0]-x[i,0])*val[i]/(val[i]-val[i+1])
        lower=max(.001,trim-step);upper=trim+step;step/=40
    return re.sub(r"(?m)^(Vfixedtrim acservo \S+ )2.5$",lambda m:m[1]+f"{trim:.13g}",trial)


def precision_cap(circuit,nf):
    if nf==10:return circuit
    pattern=r"(?im)^(Cacc_int\s+\S+\s+\S+\s+)\S+"
    # CP2 has its own measured ±1.3% corner, independent of the legacy capacitor bank.
    circuit=re.sub(pattern,lambda m:m[1]+f"{nf:.14g}n",circuit)
    # The physical integrator has no parallel resistor. The finite op-amp DC gain
    # and its resistor to the secondary reference already establish the DC solution.
    return re.sub(r"(?im)^Racc_leak\s+accn\s+servobuf\s+\S+\s*$","* Physical CP2 has no parallel resistor.",circuit)


def load_fixture(work, executable, network, fixed_samples=False, shelves=(), feedforward=(), extra="", lead_corner=None, j2=None, collector_corner=None,tl431=None,precision_nF=10,led_shift=0):
    r7, cf1, pair, cf2 = network
    circuit_tag=("R%g_C%g_R%g_C%g" % network) + "".join("_S%g_%g" % tuple(s) for s in shelves) + "".join("_FF%g_%g" % tuple(s) for s in feedforward)
    if extra: circuit_tag+="_X"+hashlib.sha256(extra.encode()).hexdigest()[:12]
    if lead_corner: circuit_tag+="_L%g_%g"%tuple(lead_corner)
    if j2 is not None: circuit_tag+=f"_J{j2:g}_v2"
    if collector_corner:circuit_tag+="_P%g_%g"%tuple(collector_corner)
    if tl431:circuit_tag+="_T"+hashlib.sha256(tl431.read_bytes()).hexdigest()[:10]
    if precision_nF!=10:circuit_tag+=f"_P2{precision_nF:g}"
    if led_shift:circuit_tag+=f"_VF{led_shift:g}"
    directory = work / "controller" / circuit_tag
    directory.mkdir(parents=True,exist_ok=True)
    archive = work / "inputs/layout_e_input_filter_study/control/release_loop_sources.zip"
    with zipfile.ZipFile(archive) as source:
        material = next(n for n in source.namelist() if n.endswith("/ac_screen.py"))
        raw = source.read(material).decode()
        template = source.read(next(n for n in source.namelist() if n.endswith("/models/fixture.cir"))).decode()
    start = raw.index("def feedback(")
    end = raw.index("def checks(", start)
    # Retain exactly the existing TL431, trim loop, tolerance stack and AC fixture.
    # This function is restricted to rendering its original native circuit text.
    function = raw[start:raw.index("    with TemporaryDirectory()",start,end)] + "    return s\n"
    function = function.replace("s=(MODELS/'fixture.cir').read_text()","s=template")
    models=HERE/"seeds"
    ns=dict(MODELS=models,template=template,re=re,np=np,sub=lambda s,pattern,value:re.sub(pattern,value,s,flags=re.M))
    exec(compile(function,material,"exec"),ns)
    if fixed_samples:
        supplier_curves=device_model.load_curves()
        dc_anchors=device_model.anchors()

    @lru_cache(maxsize=None)
    def native(ctr,pole,stack,sign,kind,bias):
        tile=directory/f"{ctr:g}_{pole:g}_{stack}_{sign}_{kind}_{bias:g}"
        cap=tile/("fixed_native.npz" if fixed_samples else "native.npz")
        if not cap.is_file():
            tile.mkdir(parents=True,exist_ok=True)
            orig=ns["feedback"](38000*(1-sign*.01),10000*(1+sign*.01),r7*1000,cf1,
                                bias,ctr,pole,stack,servo=kind*sign)
            orig=precision_cap(orig,precision_nF)
            if j2 is not None:orig=fix_j2_bias(orig,j2)
            if led_shift:
                orig,n=re.subn(r"(?m)^(Dled ledp) fbk OPTOLED$",r"\1 ledshift OPTOLED"+f"\nVledshift ledshift fbk {led_shift:.12g}",orig)
                assert n==1
            if lead_corner is not None:
                # Set RF7 and CF1 independently of the historical one-sided collector stack.
                for sym,val in (("Rlead",r7*1000*lead_corner[0]),("Cf1",cf1*1e-9*lead_corner[1])):
                    orig,n=re.subn(rf"(?m)^({sym} \S+ \S+ )\S+",lambda m:m[1]+f"{val:.14g}",orig)
                    assert n==1,sym
            for name,mult in (("Rf4",pair/1000),("Rdown",pair/1000),("Cf2",cf2/470)):
                def change(m):
                    return m[1]+f"{float(m[2])*mult:.13g}"
                orig,changes=re.subn(rf"(?m)^({name}\s+\S+\s+\S+\s+)(\S+)",change,orig)
                assert changes==1,name
            orig=orig.replace(str(models/"TL431_vendor.lib"),'"'+(models/"TL431_vendor.lib").as_posix()+'"')
            if tl431:orig=orig.replace((models/"TL431_vendor.lib").as_posix(),tl431.resolve().as_posix())
            if collector_corner:
                for sym,scale in zip(("Rf4","Rdown"),collector_corner):
                    orig,n=re.subn(rf"(?m)^({sym} \S+ \S+ )\S+",lambda m:m[1]+f"{pair*scale:.12g}",orig)
                    assert n==1,sym
            orig=orig.replace("ac dec 220 10 99990","ac dec 220 10 106000")
            orig=orig.replace("\nop\n","\nop\nset numdgt=12\nwrdata dc.dat i(vledsense) v(vcommand)\n")
            if j2 is not None:
                orig=orig.replace("wrdata dc.dat","set wr_singlescale\nwrdata trim.dat v(out) v(vcommand) v(acservo)\nwrdata dc.dat")
            for idx,(resistance,cap_nF) in enumerate(shelves,1):
                net=f"shelf_{idx}"
                orig=orig.replace("\n.control",f"\nRshelf{idx} vcommand {net} {resistance:.12g}\nCshelf{idx} {net} 0 {cap_nF*1e-9:.15g}\n.control")
            for idx,(resistance,cap_nF) in enumerate(feedforward,1):
                net=f"rf1_ff_{idx}"
                orig=orig.replace("\n.control",f"\nRrf1ff{idx} out {net} {resistance:.12g}\nCrf1ff{idx} {net} fbref {cap_nF*1e-9:.15g}\n.control")
            if extra: orig=orig.replace("\n.control","\n"+extra+"\n.control")
            parts=[]
            for slope in ((1,2,*device_model.TEMPERATURE.values()) if fixed_samples else (1,2)):
                circuit=orig
                if slope==2:
                    old=next(x for x in orig.splitlines() if x.startswith("Bopto0 "))
                    beh=old.replace("Bopto0 opto0","Braw oraw")
                    circuit=orig.replace(old,beh+"\nCstep oraw gac 1\nRstep gac 0 1G\nBopto0 opto0 0 V=V(oraw)+V(gac)")
                elif slope!=1:
                    specimen=device_model.sample(supplier_curves,ctr,dc_anchors[ctr],slope)
                    circuit=device_model.install(orig,specimen)
                case=tile/f"slope{slope}.cir";case.write_text(circuit,encoding="utf-8")
                for nm in (".spiceinit","spice.rc"):
                    shutil.copyfile(models/nm,tile/nm)
                job=[executable,"-b","-o",f"slope{slope}.log",case.name]
                try:subprocess.run(job,cwd=tile,check=True,timeout=8,stdout=subprocess.DEVNULL)
                except (subprocess.TimeoutExpired,subprocess.CalledProcessError):
                    if j2 is None:raise
                    circuit=fixed_trim(circuit,tile,executable)
                    case.write_text(circuit,encoding="utf-8")
                    subprocess.run(job,cwd=tile,check=True,timeout=15,stdout=subprocess.DEVNULL)
                op=np.loadtxt(tile/"dc.dat").reshape(-1)
                if j2 is not None:
                    _,j2op,vcop,trim=np.loadtxt(tile/"trim.dat").reshape(-1)
                    if not(abs(j2op-j2)<1e-5 and abs(vcop-bias)<.001 and .051<trim<j2-.051):
                        circuit=fixed_trim(circuit,tile,executable)
                        case.write_text(circuit,encoding="utf-8")
                        subprocess.run([executable,"-b","-o",f"slope{slope}.log",case.name],cwd=tile,check=True,stdout=subprocess.DEVNULL)
                        _,j2op,vcop,trim=np.loadtxt(tile/"trim.dat").reshape(-1)
                        if not(abs(j2op-j2)<1e-5 and abs(vcop-bias)<.001 and .051<trim<j2-.051):
                            raise RuntimeError(("J2 or commanded current operating point unreachable",tile,j2op,vcop,trim))
                        op=np.loadtxt(tile/"dc.dat").reshape(-1)
                i_led=op[1]*1000
                assert .05<i_led<30,(tile,i_led)
                a=np.loadtxt(tile/"ac.dat")
                parts.append(np.interp(FREQ,a[:,0],a[:,1])+1j*np.interp(FREQ,a[:,0],a[:,2]))
                if slope==1:led=i_led
                elif slope==2:assert abs(i_led-led)<1e-5
            np.savez(cap,one=parts[0],two=parts[1],led=led,fixed=np.asarray(parts[2:]))
        with np.load(cap) as src:
            one,two,led=src["one"],src["two"],float(src["led"])
            fixed=src["fixed"] if fixed_samples else []
        slopes=gain_range(led)
        if not np.all(np.isfinite(slopes)):raise ValueError((tile,led,slopes))
        return np.array([one,*[exact_scaled(one,two,g) for g in slopes],*fixed])
    native.folder=directory
    return native


def crossovers(f, z):
    # Test every magnitude crossing including the dense half-switching-frequency grid.
    gain=20*np.log10(abs(z))
    out=[]
    for k,i in zip(*np.where((gain[:,:-1]>=0)!=(gain[:,1:]>=0))):
        frac=-gain[k,i]/(gain[k,i+1]-gain[k,i])
        freq=f[i]*np.exp(frac*np.log(f[i+1]/f[i]))
        phase=np.unwrap(np.angle(z[k,:i+2]))*180/np.pi
        phase-=360*round((phase[0]+90)/360)
        out.append((180+phase[-2]+frac*(phase[-1]-phase[-2]),freq,k))
    if {r[2] for r in out}!=set(range(len(z))):raise ValueError("A controller has no unity crossing.")
    return out


def assess(args):
    work=args.work.resolve()
    cache=work/"plant"
    network=tuple(args.network)
    extra=args.extra.read_text() if args.extra else ""
    native=load_fixture(work,str(args.ngspice.resolve()),network,args.fixed_samples,args.shelf,args.feedforward,extra,args.lead_corner,args.j2_dc,precision_nF=args.precision_nf)
    names=FAMILIES+(FIXED_FAMILIES if args.fixed_samples else ())
    rows=[];digest=json.loads((cache/"complete.json").read_text())["board_sha256"]
    reference={(r["name"],int(r["case_index"])):float(r["fast_PM_deg"])
               for r in read(ROOT/"simulation_FW/results/protected_corners.csv")}
    for osc in (196000,200000,204000):
        f=np.load(cache/f"{osc}_Hz.npy")
        meta=read(cache/f"{osc}_cases.csv")
        power=np.memmap(cache/f"{osc}_plant.c64",mode="r",dtype=np.complex64,shape=(len(meta),len(f)))
        delay=np.exp(-2j*np.pi*f*400e-9)
        @lru_cache(maxsize=125)
        def grid_optics(ctr,pole,stack,sign,stage,b):
            values=native(ctr,pole,stack,sign,stage,b)
            out=[]
            for y in values:
                out.append(np.exp(np.interp(np.log(f),np.log(FREQ),np.log(abs(y)))+
                                  1j*np.interp(np.log(f),np.log(FREQ),np.unwrap(np.angle(y)))))
            return np.array(out)
        for i,r in enumerate(meta):
            idx=int(r["case_index"])
            if args.directed and not (r["network"]=="final_6.8uH_30uF" or (idx in {20,49,73,165,199,203,223,227} and "src6.8uH" in r["network"])):continue
            gain=float(r["gain_factor"])
            center=1.25+100/610
            bias=center+gain*(float(r["bias"])-center)
            lower=math.floor(bias/.05)*.05
            q=(bias-lower)/.05
            spec=(float(r["ctr"]),float(r["pole_Hz"]),int(r["ac_stack"]),int(r["lead_tolerance_sign"]))
            plant=-delay*power[i]/gain
            def stage(n):
                return plant*((1-q)*grid_optics(*spec,n,round(lower,3))+q*grid_optics(*spec,n,round(lower+.05,3)))
            fast=stage(2)
            total=stage(1)
            fast_cross=crossovers(f,fast);slow_cross=crossovers(f,(total-fast)/(1+fast))
            minimum=min(fast_cross);maximum=max(fast_cross)
            constant=[x for x in fast_cross if x[2]==0]
            row=dict(source=r["network"],case_index=idx,input_V=int(r["vin"]),load_A=float(r["load"]),clock_Hz=osc,
                     DC_CTR=spec[0],pole_Hz=spec[1],fast_min_deg=minimum[0],min_fc_Hz=minimum[1],min_curve=names[minimum[2]],
                     fast_max_deg=maximum[0],max_fc_Hz=maximum[1],max_curve=names[maximum[2]],
                     constant_min_deg=min(constant)[0],constant_max_deg=max(constant)[0],
                     slow_min_deg=min(slow_cross)[0],slow_max_deg=max(slow_cross)[0],board_sha256=digest)
            if network==(82.,8.2,1000.,470.):
                delta=abs(reference[r["network"],idx]-row["constant_min_deg"])
                if delta>.025:raise ValueError(("Archived fast return ratio mismatch",row,delta))
            rows.append(row)
        grid_optics.cache_clear()
        print(osc,len(rows),flush=True)
    if not args.directed:assert len(rows)==19926
    name=("R%g_C%g_R%g_C%g"%network)+"".join("_S%g_%g"%tuple(s) for s in args.shelf)+"".join("_FF%g_%g"%tuple(s) for s in args.feedforward)+("_fixed" if args.fixed_samples else "")+("_directed" if args.directed else "_all")
    if extra:name+="_X"+hashlib.sha256(extra.encode()).hexdigest()[:12]
    if args.lead_corner:name+="_L%g_%g"%tuple(args.lead_corner)
    if args.j2_dc is not None:name+=f"_J{args.j2_dc:g}"
    if args.precision_nf!=10:name+=f"_P2{args.precision_nf:g}"
    out=HERE/"phase_band"/name
    write(out/"cases.csv",rows)
    bounds=[]
    for v in (40,50,60):
        gr=[r for r in rows if r["input_V"]==v]
        for label,key in (("minimum","fast_min_deg"),("maximum","fast_max_deg")):
            found=(min if label=="minimum" else max)(gr,key=lambda r:r[key])
            bounds.append(dict(endpoint=label,phase_margin_deg=found[key],passed=45<=found[key]<=75,
                               evaluated_pairs=len(gr),out_of_band=sum(r["fast_min_deg"]<45 or r["fast_max_deg"]>75 for r in gr),**found))
    write(out/"bounds.csv",bounds)
    print(name,[(r["input_V"],r["endpoint"],round(r["phase_margin_deg"],3),r["out_of_band"]) for r in bounds],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ngspice",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--network",type=float,nargs=4,required=True,metavar=("RF7_KOHM","CF1_NF","RF4_RF5_OHM","CF2_PF"))
    p.add_argument("--directed",action="store_true")
    p.add_argument("--fixed-samples",action="store_true")
    p.add_argument("--shelf",metavar=("OHM","NF"),type=float,nargs=2,action="append",default=[])
    p.add_argument("--feedforward",metavar=("OHM","NF"),type=float,nargs=2,action="append",default=[])
    p.add_argument("--lead-corner",nargs=2,type=float,metavar=("RF7_RATIO","CF1_RATIO"))
    p.add_argument("--extra",type=Path,help="DC-coupled native secondary/primary correction fragment")
    p.add_argument("--j2-dc",type=float,help="Hold J2 DC and solve for the precision trim and actual IF")
    p.add_argument("--precision-nf",type=float,default=10)
    assess(p.parse_args())
