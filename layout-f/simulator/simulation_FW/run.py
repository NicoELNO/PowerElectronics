"""Run native ngspice fixtures and extract verified numerical measurements."""
import argparse, csv, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from routing import apply

HOME=Path(__file__).resolve().parent
def read(p):return p.read_text(encoding="latin-1")
def csvout(p,rows):
    if not rows:return
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("w",newline="",encoding="utf-8") as f:
        cols=list(dict.fromkeys(k for row in rows for k in row))
        w=csv.DictWriter(f,cols);w.writeheader();w.writerows(rows)
def config():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("suites",nargs="*",default=["all"])
    a.add_argument("--stage-only",action="store_true",help="Rebuild exact native cases without running them or publishing measurements")
    a.add_argument("--params",type=Path,default=HOME/"routed.json");a.add_argument("--work",type=Path,default=Path(tempfile.gettempdir())/"group15-layout-f-sim")
    a.add_argument("--lines",type=int,nargs="+",choices=[40,50,60],default=[40,50,60])
    a.add_argument("--out",type=Path,default=HOME/"results");a.add_argument("--workers",type=int,default=4)
    a.add_argument("--startup-assembly",type=Path,help="Board-specific SS capacitor population for BUS_READY qualification")
    a.add_argument("--ngspice",default=os.getenv("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"))
    return a.parse_args()
def setup(a):
    p=json.loads(a.params.read_text(encoding="utf-8-sig"));a.work=a.work.resolve();a.out=a.out.resolve()
    out=a.out;out.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True)
    base=a.work/"inputs"
    if not (base/".complete").exists():
        with zipfile.ZipFile(HOME/"source/reference_models.zip") as z:z.extractall(base)
        (base/".complete").touch()
    if not a.ngspice:raise SystemExit("Install ngspice 47 or set NGSPICE to the absolute console executable")
    a.ngspice=str(Path(a.ngspice).resolve())
    return p,base
def measures(s):
    return {m[1].lower():float(m[2]) for m in re.finditer(r"^([a-zA-Z][a-zA-Z0-9_]+)\s*=\s*([-+.\deE]+)",s,re.M)}
def build(src,s,p,d):
    d.mkdir(exist_ok=True,parents=True)
    if src is not None:
        for lib in src.parent.iterdir():
            if lib.is_file() and lib.suffix.lower()==".lib":shutil.copyfile(lib,d/lib.name)
        for inc in re.findall(r"^\.include\s+([^\n]+)",s,re.M|re.I):
            inc=inc.strip().strip('"');file=src.parent/inc
            if file.is_file():
                shutil.copyfile(file,d/file.name);s=s.replace(inc,file.name)
        init=src.parent/".spiceinit"
        if init.is_file():
            for n in (".spiceinit","spice.rc"):shutil.copyfile(init,d/n)
    s=apply(s,p) if p is not None else s;(d/"case.cir").write_text(s,encoding="latin-1")
    return d
def spice(a,d,fields):
    r=subprocess.run([a.ngspice,"-b","-o","run.log","case.cir"],cwd=d,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    log=read(d/"run.log");m=measures(log)
    if r.returncode or re.search(r"aborted|fatal error|doAnalyses:.*timestep|circuit not parsed",log,re.I) or any(k not in m for k in fields):raise RuntimeError(d.name+" missing "+str(set(fields)-set(m))+" "+log[-1600:])
    return m
def collect(a,p,base):
    import numpy as np
    lib=base/"layout_e_bypass_selection"
    tests=[]
    def case(group,src,tag,v,keys,*args):
        if group in a.suites or "all" in a.suites:tests.append((group,src,tag,v,keys,args))
    for v in a.lines:
        for w in {40:[4642,4651,4656,4660],50:[3645,3680],60:[3020,3052]}[v]:
            case("timing",lib/f"power/timing/{v}_guard_diode_{w}/case.cir",f"{v}_{w}",v,["end_time","excess_a","bus_p199","isource","ploss_bypass"],w)
        if v==40:
            for w in (4642,4651,4656,4660):
                case("commutation",lib/f"power/timing/{v}_guard_diode_{w}/case.cir",f"{v}_{w}",v,["end_time","excess_a","bus_p199"],w)
        case("loss_probe",lib/f"power/routed_load/{v}_guard_diode/case.cir",str(v),v,["end_time","iprimary_rms"])
        case("power",lib/f"power/routed_load/{v}_guard_diode/case.cir",str(v),v,["end_time","mean_j2","isource","ploss_bypass","q4pk"])
        case("regulated",lib/f"power/two_loop_40ms/{v}_guard/case.cir",str(v),v,["end_time","mean_j2","isource","ploss_bypass","guardhead"])
        case("load",lib/f"power/load_return/{v}_guard_diode/case.cir",str(v),v,["j2before","peak_release","return_v_min","event_fault"])
        case("overload",lib/f"system/overload/{v}V/case.cir",str(v),v,["latch_at","comparator_at","base_fault","event_fault"])
        for speed in ("fast","slow"):
            case("startup",lib/f"post_ready/{v}_{speed}/case.cir",f"{v}_{speed}",v,["max_input","busfinal"],speed)
            case("startwindow",lib/f"post_ready/window_{v}_{speed}/case.cir",f"{v}_{speed}",v,["event_margin","event_fault"],speed)
        for level in ("nominal","stress"):
            case("receiver",lib/f"system/final_rx_{level}_{v}V_5nH/case.cir",f"{v}_{level}",v,[],level)
        case("reconnect",lib/f"precharge/cold_plug/charged60_to_{v}V.cir",str(v),v,["peak","revqb","minsrc"])
    for v in a.lines:
        case("reference",base/f"layout_e_input_filter_study/emi/runs/rx_damped_nominal_v{v}/case.cir",str(v),v,[],"nominal")
    case("gate",lib/"parts/gate_drive.cir","turn_on",0,["t_ten"])
    def job(t):
        group,src,tag,v,fields,extra=t
        dest=a.work/"cases"/group/tag;answer=a.out/"cases"/group/(tag+".json")
        signature=hashlib.sha256(a.params.read_bytes()+Path(__file__).read_bytes()+(HOME/"routing.py").read_bytes()+src.read_bytes()).hexdigest()
        if not a.stage_only and answer.is_file():
            prior=json.loads(answer.read_text())
            if prior.get("signature")==signature:return group,prior["result"]
        s=read(src)
        if group=="regulated" and "Dguardcatch" not in s:
            s=s.replace("Rj1guard connector", "Dguardcatch j1protected connector DESTR\n.model DESTR D(Is=12n N=1.6 Rs=.028 Cjo=110p Vj=.8 M=.5 Tt=20n BV=200 IBV=1m)\nRj1guard connector")
        if group=="startup" and "Dguardcatch" not in s:
            s=s.replace("Rguard j1","Dguardcatch raw j1 DESTR\n.model DESTR D(Is=12n N=1.6 Rs=.028 Cjo=110p Vj=.8 M=.5 Tt=20n BV=200 IBV=1m)\nRguard j1")
        if group=="reference":
            start=s.index("Lcommon filt_in ");end=s.index("Lbulkesl bus ")
            s=(s[:start]+s[end:]).replace(" filt_in "," bus ")
        if group=="loss_probe":
            idx=s.index(".control")
            s=s[:idx]+".save i(Lleak)\n"+s[idx:]
            s=s.replace("quit\n.endc","meas tran iprimary_rms rms i(Lleak) from=700u to=800u\nquit\n.endc")
        if group in ("power","regulated"):
            win="700u to=800u" if group=="power" else "39m to=40m"
            idx=s.index(".control")
            s=s[:idx]+".save i(Lj1guard) i(Lchoke) i(Lfoil0) i(Lfoil1) i(Lfoil2) i(Lsource)\n"+s[idx:]
            metrics="".join(f"meas tran {name} rms i({ind}) from={win}\n" for name,ind in (("iguard_rms","Lj1guard"),("ifilter_rms","Lchoke"),("ifilm1_rms","Lfoil0"),("ifilm2_rms","Lfoil1"),("ifilm3_rms","Lfoil2")))
            s=s.replace("quit\n.endc",metrics+"quit\n.endc")
        used=dict(p)
        used["precision_tolerance"]=group in ("startup","startwindow")
        if group in ("regulated","load","overload","power","loss_probe","startup","startwindow") or (group=="receiver" and extra[0]=="nominal"):
            used["manufacturer_guard_model"]="hot"
        if group=="regulated":
            s=s.replace(".control",".save v(accp) v(accref) v(servo)\n.control",1)
            s=s.replace("quit\n.endc","meas tran fw_servo_mean avg v(servo) from=39m to=40m\nmeas tran fw_accp_mean avg v(accp) from=39m to=40m\nquit\n.endc")
        if group=="commutation":
            used["bridge_delta"]={**p.get("bridge_delta",{}),"L_H":0}
        build(src,s,None if group=="reference" else used,dest)
        if group in ("regulated","load","overload","power"):
            import runpy
            casefile=dest/"case.cir"
            for package in ("power","disturbance"):
                hook=HOME.parent/"verification_FW"/package/"probe.py"
                if hook.is_file():
                    instrument=runpy.run_path(str(hook))["instrument"]
                    casefile.write_text(instrument(read(casefile),group),encoding="latin-1")
            if group=="load":
                extra="linearize v(out) v(mem)\nset wr_singlescale\nset wr_vecnames\nwrdata fw_load_trace.dat v(out) v(mem)\n"
                casefile.write_text(read(casefile).replace("quit\n.endc",extra+"quit\n.endc"),encoding="latin-1")
            if group=="overload":
                extra=""
                for tag,trigger in (("comparator","v(guarded)=0.895"),("latch","v(mem)=2.5")):
                    for quantity,vec in (("primary","v(shuntamps)"),("choke","i(vprobe)")):
                        extra+=f"meas tran {quantity}_at_{tag} FIND {vec} WHEN {trigger} RISE=1 TD=5m\n"
                casefile.write_text(read(casefile).replace("quit\n.endc",extra+"quit\n.endc"),encoding="latin-1")
        if a.stage_only:
            return group, None
        try:
            m=spice(a,dest,fields)
        except RuntimeError as err:
            if group!="startup":
                original=read(dest/"case.cir")
                for setting in ("cshunt=10f","cshunt=100f","cshunt=1p","klu cshunt=100f"):
                    attempt=re.sub(r"^\.options ",lambda _m:".options "+setting+" ",original,count=1,flags=re.I|re.M)
                    (dest/"case.cir").write_text(attempt,encoding="latin-1")
                    try:
                        m=spice(a,dest,fields);m["solver_fallback"]=setting;break
                    except RuntimeError:continue
                else:raise err
            else:
                # The vendor OPA model is sensitive to adaptive time stepping.
                # Halve the maximum step and require a complete 0.915 s restart.
                original=read(dest/"case.cir")
                for step in (12,9,6,3,1.5):
                    (dest/"case.cir").write_text(original.replace("0 18u uic",f"0 {step}u uic"),encoding="latin-1")
                    try:
                        m=spice(a,dest,fields)
                        if m.get("tlast",0)<.91499:continue
                        m["solver_maxstep_us"]=step;break
                    except RuntimeError:continue
                else:raise err
        if group=="gate":m={k:v for k,v in m.items() if not k.startswith("initial")}
        if group in ("timing","commutation"):m["width_ns"]=extra[0]
        if group=="load":
            m["rise_V"]=m["peak_release"]-m["j2before"]
            trace=np.loadtxt(dest/"fw_load_trace.dat",skiprows=1)
            trace=trace[trace[:,0]>=.0019][::8]
            save=a.out/"load_waveforms"/(str(v)+".csv");save.parent.mkdir(parents=True,exist_ok=True)
            np.savetxt(save,trace,delimiter=",",header="time_s,J2_V,latch_V",comments="")
        if group=="overload" and (dest/"fw_fault_native.dat").is_file():
            native=np.loadtxt(dest/"fw_fault_native.dat")
            output=a.out/"overload_waveforms"/(str(v)+".dat")
            output.parent.mkdir(exist_ok=True,parents=True)
            # Keep exact adaptive observations through the fault, starting 20 us
            # before the commanded overload. Full pre-event trace remains in the case.
            np.savetxt(output,native[native[:,0]>=.00498],fmt="%.9e")
        if group in ("startup","startwindow"):m["speed"]=extra[0]
        if group in ("receiver","reference"):
            emi=base/"layout_e_input_filter_study/emi"
            sys.path.insert(0,str(emi))
            from measure import measure
            from screen import F,level,limit
            kind=extra[0]
            clk=1 if kind=="nominal" else json.loads((emi/f"results/damped_mismatch_v{v}.json").read_text())["parameter_vector"][7]
            spectrum=measure(dest,clk);f=F*clk;y=level(spectrum["vr"][4]);margin=limit(f)-y
            idx=np.flatnonzero((f>=150000)&(f<=30e6));j=idx[margin[idx].argmin()]
            m=dict(kind=kind,frequency_Hz=f[1],tone_dBuV=y[1],minimum_margin_dB=margin[j],limiting_Hz=f[j],quarter_window_minimum_dB=min((limit(f)-level(q))[idx].min() for q in spectrum["quarters"]))
            csvout(a.out/f"spectra/{group}_{tag}.csv",[dict(frequency_Hz=x,one_port_dBuV=z,margin_dB=y) for x,z,y in zip(f,y,margin)])
            (dest/"receiver.raw").unlink()
        m={"line_V":v,**m}
        answer.parent.mkdir(exist_ok=True,parents=True);answer.write_text(json.dumps({"signature":signature,"result":m},indent=2))
        print("Finished",group,tag,flush=True)
        return group,m
    from concurrent.futures import as_completed
    data={};errors=[]
    with ThreadPoolExecutor(a.workers) as e:
        futures={e.submit(job,t):t for t in tests}
        for f in as_completed(futures):
            try:
                group,m=f.result()
                if m is None:continue
                data.setdefault(group,[]).append(m)
                csvout(a.out/(group+".csv"),sorted(data[group],key=lambda r:(r["line_V"],str(r.get("kind",r.get("speed",""))),r.get("width_ns",0))))
            except Exception as x:
                err=str(x);print("ERROR",futures[f][:3],err,flush=True);errors.append((str(futures[f][:3]),err))
    if errors:raise RuntimeError(errors)
def main():
    a=config();p,base=setup(a);collect(a,p,base)
if __name__=="__main__":main()

