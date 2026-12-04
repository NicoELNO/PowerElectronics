"""Run handoff tolerance studies with routed values and preserve their result tables."""
import hashlib, os, json, shutil, subprocess, sys, re, runpy, tempfile
from pathlib import Path
from unittest.mock import patch
from run import HOME,config,setup
from routing import apply
from we_hcf import NOMINAL_PF, C_LIMITS_PF, L_LIMITS_UH

def check_replace(src,old,new):
    if old not in src:raise ValueError("fixture changed at "+old)
    return src.replace(old,new)
def ccompile(src,dst,dll=False):
    cc=os.getenv("CC") or shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc:
        cmd=[cc,"-O2",str(src),"-o",str(dst)]
        if dll:cmd+=["-shared"]+([] if os.name=="nt" else ["-fPIC"])
        elif os.name!="nt":cmd+=["-lm"]
        return subprocess.run(cmd,check=True)
    if os.name!="nt":raise RuntimeError("C compiler is required for firmware replay")
    vs=Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
    inst=subprocess.check_output([str(vs),"-latest","-products","*","-requires","Microsoft.VisualStudio.Component.VC.Tools.x86.x64","-property","installationPath"],text=True).strip()
    vc=max((Path(inst)/"VC/Tools/MSVC").glob("*"),key=lambda x:x.name)
    sdk=Path(os.environ["ProgramFiles(x86)"])/"Windows Kits/10"
    version=max(x.name for x in (sdk/"Include").iterdir() if (x/"ucrt").is_dir())
    bins=vc/"bin/Hostx64/x64"
    includes=[vc/"include"]+[sdk/"Include"/version/k for k in ("ucrt","shared","um")]
    libs=[vc/"lib/x64"]+[sdk/"Lib"/version/k/"x64" for k in ("ucrt","um")]
    env={**os.environ,"PATH":str(bins)+os.pathsep+os.environ["PATH"],"INCLUDE":os.pathsep.join(map(str,includes)),"LIB":os.pathsep.join(map(str,libs))}
    cmd=[str(bins/"cl.exe"),"/nologo","/std:c11","/O2"]+(["/LD"] if dll else [])+[str(src),"/link"]+(["/EXPORT:simulate_tick"] if dll else [])+["/OUT:"+str(dst)]
    return subprocess.run(cmd,env=env,cwd=dst.parent,check=True,stdout=subprocess.DEVNULL)
def main():
    import argparse
    import csv
    local=argparse.ArgumentParser(add_help=False)
    local.add_argument("--measured-bridge",type=Path,help="Nominal switched LISN folders 40/50/60 with the actual board current harmonics")
    study_options,remaining=local.parse_known_args()
    sys.argv[1:]=remaining
    a=config();p,master=setup(a);groups=a.suites
    # Loop scripts import a source module named run. Avoid shadowing it.
    if "run" in sys.modules:del sys.modules["run"]
    st=a.work/"study_sources";st.mkdir(exist_ok=True)
    for suite in groups:
        root=st/suite
        if not root.exists():shutil.copytree(master,root)
        b=root/"layout_e_bypass_selection"
        inp=root/"layout_e_input_filter_study"
        rb=p["bypass_mohm"]*.001
        rp=p["filter_mohm"]*.001
        rg=p["guard_mohm"]*.001
        es=p["film_loop_nh"];foil=p["film_component_esl_nh"]
        shared=p["common_return_nh"]
        bypass=p["bypass_loop_nh"];con=p["connector_loop_nh"];catch=p["catch_loop_nh"];fc=p["filter_loop_nh"]
        traces=[v*.001 for v in p.get("film_trace_mohm",[0]*3)]
        matrix=p.get("film_pcb_matrix_nh")
        files=[];args=[];reroute=True
        if suite in ("control","injection"):
            reroute=False
            if suite=="control":
                model=inp/"control/coupled_loop.py"
                raw=(master/"layout_e_input_filter_study/control/coupled_loop.py").read_text()
                raw=check_replace(raw,"Zout_max_ohm=zmax", "Zout_at_ratio_ohm=(abs(outz[k]) if f.name!='stiff' else 0),Zin_at_ratio_ohm=(1/abs(yconv[usable][k]) if f.name!='stiff' else 0),Zin_at_Zout_peak_ohm=(1/abs(yconv[usable][np.argmax(abs(outz))]) if f.name!='stiff' else 0),Zout_max_ohm=zmax")
                raw=check_replace(raw,"for j in np.flatnonzero(grid<=osc/10)[::12]:","for j in np.unique(np.r_[np.flatnonzero(grid<=osc/10)[::12],k,np.argmax(abs(outz))]):")
                model.write_text(raw,encoding="utf-8")
            if suite=="injection":
                # Extend the independent physical TL431/optocoupler injection
                # with nominal light- and weak-opto operating points.
                inject=inp/"control/spice_loop_injection.py"
                raw=(master/"layout_e_input_filter_study/control/spice_loop_injection.py").read_text()
                raw=check_replace(raw,"('nominal','minimum')","('nominal','minimum','light_typical','weak_rated','weak_light')")
                raw=check_replace(raw,"osc=200000.; amps=5.;rr=","osc=200000.; amps=1.5 if family in ('light_typical','weak_light') else 5.;rr=")
                raw=check_replace(raw,"ctr=.9; pole=10000.;gain=1.","ctr=.4 if family.startswith('weak') else .9; pole=5000. if family.startswith('weak') else 10000.;gain=1.")
                raw=check_replace(raw,"'Racc_top':38000.","'Racc_top':37999.2")
                inject.write_text(raw,encoding="utf-8")
            f=b/"system/run_loop.py";s=f.read_text()
            s=check_replace(s,"extraL=1.5 if protected","extraL=1.486 if protected")
            s=check_replace(s,"(('_lo',-.3),('_hi',.3))","(('_lo',-.211),('_hi',.239))")
            s=check_replace(s,"extraR=.004",f"extraR={rg:.14g}").replace(".0076",f"{rb:.14g}")
            s=s.replace("source_L=.105+extraL",f"source_L=.1+{(con+bypass)*.001:.12g}+extraL").replace("f.source_L+.005+extraL",f"f.source_L+{(con+bypass)*.001:.12g}+extraL").replace("source_L=.1+l+extraL",f"source_L=.1+l+{con*.001:.14g}+extraL")
            # Series parasitics contribute fully at DC. Retain the component
            # hot/cold spread while replacing the assumed 3 mOhm copper.
            add=f",Rfilm=f.Rfilm+{sum(traces)/9:.12g},R=f.R+{(rp-.01452):.14g},L=f.L+{fc*.001:.14g},film_esl_nH={shared:.14g}+1/sum(1/(x+y) for x,y in zip({es!r},{foil!r}))"
            s=s.replace("source_drop_V=.045)", "source_drop_V=.045"+add+")")
            # Keep the archived unmodified baseline used for self-checking the
            # 246 original bare plants. The F coupled plant and input admittance
            # both receive the hot bridge-path delta at the actual load.
            dr=p.get("bridge_delta",{}).get("R_ohm",0)
            s=s.replace("cl.HERE=new",f"""cl.HERE=new
original_coupled=cl.coupled
original_bare=cl.bare_twoport
def routed_args(args):
    trial=list(args)
    trial[-2]+={dr:.14g}*float(trial[7])*cl.NTR
    trial[-1]+={dr:.14g}
    return tuple(trial)
def routed_coupled(args,*rest,**kw):
    return original_coupled(routed_args(args),*rest,**kw)
def routed_bare(args,*rest,**kw):
    return original_bare(routed_args(args),*rest,**kw)
cl.coupled=routed_coupled
cl.bare_twoport=routed_bare
""")
            args=["--protected"]+(["--injection"] if suite=="injection" else [])
            files=["protected_spice_injection.csv","protected_spice_bode.csv"] if suite=="injection" else ["protected_corners.csv","protected_summary.csv","protected_impedance.csv"]
        elif suite in ("emi","emi_curves","emi_1836","emi_vendor"):
            f=b/"system/emi_sweep.py";s=f.read_text();reroute=False;args=["--catch"]
            if study_options.measured_bridge:
                # The tolerance search scales clock positions and passive values
                # around the currents delivered by the newly closed-loop bridge.
                for v in (40,50,60):
                    source=study_options.measured_bridge/str(v)/"measured_bridge_harmonics.csv"
                    rows=list(csv.DictReader(source.open(encoding="utf-8-sig")))
                    if len(rows)!=306 or any(row["board_sha256"]!=p["board_sha256"] or
                            float(row["frequency_Hz"])!=(i+1)*100000 or float(row["bridge_current_rms_A"])<0
                            for i,row in enumerate(rows)):
                        raise ValueError(f"{source} is incomplete or from a different board")
                    shutil.copyfile(source,f.parent/f"actual_bridge_{v}.csv")
                s=check_replace(s,"srms=spectrum(v)[0]",
                    "srms=np.genfromtxt(here/f'actual_bridge_{v}.csv',delimiter=',',names=True,usecols=(1,))['bridge_current_rms_A']")
            s=check_replace(s,"(1.08,1.8)",repr(L_LIMITS_UH))
            s=check_replace(s,"(8,30)",repr(C_LIMITS_PF))
            s=check_replace(s,"(0,3)",f"({shared*.8:.12g},{shared*1.2:.12g})")
            s=check_replace(s,"[(5,43)]*3",f"{[(round(18+u*.8,7),round(45+u*1.2,7)) for u in es]!r}")
            winding_r=p["guard_component"]["R_winding_125C_mohm"]*.001
            s=check_replace(s,".0024+s*gl*1e-6",f"{winding_r:.14g}+s*gl*1e-6")
            s=check_replace(s,"+.0016","")
            s=s.replace("105e-9",f"{(100+bypass)*1e-9:.12g}").replace(".0076*10/10.0076",f"{rb*10/(10+rb):.14g}")
            s=check_replace(s,"r+s*esl*1e-9","r+np.array("+repr(traces)+")[:,None,None]+s*esl*1e-9")
            if matrix:
                m=[matrix[i][j]-shared for i,j in ((0,1),(0,2),(1,2))]
                start=s.index("        zfilm=1/");end=s.index("        zpa=",start)
                s=s[:start]+f"""        z=r+np.array({traces!r})[:,None,None]+s*esl*1e-9+1/(s*cap*10e-6)
        a0,a1,a2=z
        b,c,d=[s*x*1e-9 for x in {m!r}]
        det=a0*a1*a2-a0*d*d-a1*c*c-a2*b*b+2*b*c*d
        cof=a1*a2-d*d+a0*a2-c*c+a0*a1-b*b+2*(c*d-b*a2+b*d-c*a1+b*c-a0*d)
        zfilm=det/cof+s*shared*1e-9
"""+s[end:]
            s=check_replace(s,".01452+s*6.8e-6*lt",f"{rp:.14g}+s*(6.8e-6*lt+{fc*1e-9:.12g})")
            caps=p.get("capacitance_pf",{})
            extra_c=caps.get("FILTER_PA--VIN",0)+caps.get("VIN_FEED--VIN",0)
            direct=caps.get("J1_PLUS--VIN",0)
            s=s.replace("s*cpbase*cp","s*(cpbase*cp+"+repr(extra_c*1e-12)+")")
            # Solve the passive three-node circuit with a direct stray around
            # both chokes. The additional 0–3 pF covers unextracted connector
            # and coplanar fringe; reported parameter vector ends with pF.
            s=s.replace("def test(par,frange=", f"bounds.append({tuple(p.get('direct_stray_sweep_pf',[0,3]))!r})\n    def test(par,frange=")
            s=s.replace("if catch:c=np.r_[c,110.]","if catch:c=np.r_[c,110.]\n            c=np.r_[c,1.5]")
            s=s.replace("g=zb/(zb+zl+zpa)*zpa/feed*lis*50/(50+1/(s*1e-7))",f"""zlead=2*lis+.020+s*100e-9
        yjr=1/zguard+s*{caps.get('J1_PLUS--VIN_RAW',0)*1e-12:.14g}
        yrp=1/10+1/({rb:.14g}+s*{bypass*1e-9:.14g})+s*{(caps.get('VIN_RAW--VIN_FEED',0)+caps.get('VIN_RAW--FILTER_PA',0)+caps.get('FILTER_PA--VIN_RAW',0))*1e-12:.14g}
        yrb=s*{caps.get('VIN_RAW--VIN',0)*1e-12:.14g}
        den=yrp+yjr+yrb
        yg=yjr*yrp/den+s*{(caps.get('J1_PLUS--FILTER_PA',0)+caps.get('J1_PLUS--VIN_FEED',0))*1e-12:.14g}
        yl=1/zl+yrp*yrb/den; yx=yjr*yrb/den+s*({direct:.14g}+other[-1])*1e-12
        yj=1/zlead+yg+yx; yp=yg+yl+1/zfilm; yb=1/zb+yl+yx
        det=yj*yp*yb-yj*yl**2-yp*yx**2-yb*yg**2-2*yg*yl*yx
        g=(yg*yl+yx*yp)/det/zlead*lis*50/(50+1/(s*1e-7))""")
            # Preserve the physical catch capacitance on its own routed branch.
            s=s.replace("if catch: gc=gc+other[12]", "if catch: cj=other[12]")
            s=s.replace("feed=2*lis",f"if catch: zguard=parallel(zguard,s*{catch*1e-9:.12g}+.028+1/(s*cj*1e-12))\n        zguard=zguard+{rg-winding_r:.14g}+s*{con*1e-9:.14g}\n        feed=2*lis")
            s=s.replace("if test(c)[0]<test(best)[0]:best=c","c=np.clip(c,*np.asarray(bounds).T)\n            if test(c)[0]<test(best)[0]:best=c")
            # Sequential child avoids implicit Windows importing the original
            # unpatched source when starting a worker process.
            s=s.replace("with ProcessPoolExecutor(max_workers=2) as p: rows=list(p.map(line,(40,50,60)))","rows=[line(v) for v in (40,50,60)]")
            if suite=="emi_curves":
                previous=json.loads((a.out/"final_passive_emi_catch.json").read_text())
                seeds={int(r["V"]):r["values"] for r in previous}
                j=s.index("    sample=qmc.");k=s.index("    fs,lv,ma=test(best",j)
                s=s[:j]+f"    best=np.array({seeds!r}[v])\n"+s[k:]
            s=s.replace("    return dict(V=v,frequency_Hz=", "    np.savetxt(here/f'passive_spectrum_{v}.csv',np.c_[fs[0],lv[0],limit(fs[0])-lv[0]],delimiter=',',header='frequency_Hz,one_port_dBuV,margin_dB',comments='')\n    return dict(V=v,frequency_Hz=")
            files=([] if suite=="emi_curves" else ["final_passive_emi_catch.json"])+[f"passive_spectrum_{v}.csv" for v in (40,50,60)]
            if suite=="emi_1836":
                s=check_replace(s,"frange=(150e3,30e6)","frange=(1835999,1836001)")
                s=check_replace(s,"fs=clk*F[None,:]","clk=np.full_like(clk,1.02);fs=clk*F[None,:]")
                s=check_replace(s,"[(.15e6,.35e6),(.35e6,1e6),(1e6,5e6),(5e6,30e6)]","[(1835999,1836001)]")
                s=check_replace(s,"fs,lv,ma=test(best,details=True)","best[7]=1.02;fs,lv,ma=test(best,details=True)")
                s=check_replace(s,"final_passive_emi_catch.json","target_1836kHz.json")
                files=["target_1836kHz.json"]
            if suite=="emi_vendor":
                # The legal L endpoints still come from the datasheet's 1.5 uH ±15%.
                # Centre the winding-capacitance uncertainty on the manufacturer's fit.
                s=check_replace(s,repr(C_LIMITS_PF),repr((9.173/2,9.173*2)))
                original=f"parallel({winding_r:.14g}+s*gl*1e-6,1/(s*gc*1e-12))"
                s=check_replace(s,original,f"parallel({original},1082.)")
                s=check_replace(s,"final_passive_emi_catch.json","vendor_passive_emi.json")
                s=s.replace("passive_spectrum_{v}.csv","vendor_passive_spectrum_{v}.csv")
                files=["vendor_passive_emi.json"]+[f"vendor_passive_spectrum_{v}.csv" for v in (40,50,60)]

        elif suite=="edge":
            f=b/"edge/final_sweep.py";s=f.read_text();args=["--catch"];files=["final_edge_with_catch.csv"]
        elif suite=="curves":
            f=b/"parts/check_fig15.py";s=f.read_text().replace("[37.6,64.6,71.4,95,105]","[95,105]");files=["fig15_hotplug.csv","fig15_c0g_temperature.csv"]
            s=check_replace(s,"[(1.2,30,'high'),(1.5,15.5,'typ'),(1.8,8,'typ')]",
                            repr([(L_LIMITS_UH[0],C_LIMITS_PF[1],"high"),(1.5,NOMINAL_PF,"typ"),(L_LIMITS_UH[1],C_LIMITS_PF[0],"typ")]))
        elif suite=="threshold":
            f=b/"parts/check_threshold.py";s=f.read_text();files=["threshold_sensitivity.csv"]
            prev=a.out/"fig15_hotplug.csv"
            if not prev.exists():raise RuntimeError("Run curves first so threshold uses the routed limiting case")
            shutil.copyfile(prev,f.parent/prev.name)
            actual=a.work/"study_sources"/"curves"/"layout_e_bypass_selection"/"parts"/"fig15_cases"
            shutil.copytree(actual,f.parent/"fig15_cases",dirs_exist_ok=True)
        elif suite=="disconnect":
            f=b/"precharge/disconnect.py";s=f.read_text();files=["disconnect.csv"]
        elif suite=="driver":
            f=b/"parts/check_driver.py";s=f.read_text();files=["driver_startup.csv"]
        elif suite=="sequence":
            f=b/"precharge/precharge_cosim.py";s=f.read_text();files=["sequence_ngspice.csv"]
            s=check_replace(s,"rb=.0076 if nominal",f"rb={rb:.14g} if nominal").replace("for v in (40,60) for fault","for v in (40,50,60) for fault")
            # Windows retains a loaded DLL until process exit.
            s=s.replace("with tempfile.TemporaryDirectory() as td:", "if True:\n        td=tempfile.mkdtemp(dir=HERE)")
            # USB/ATtiny state decisions remain exactly as delivered.
            s=s.replace("subprocess.run(['cc','-dynamiclib','-O2',str(HERE/'firmware/interlock.c'),'-o',LIB],check=True)","ccompile(HERE/'firmware/interlock.c',Path(LIB),True)")
        elif suite=="firmware":
            f=b/"precharge/control_sweep.c";s=f.read_text().replace(".0076",f"{rb:.14g}").replace(".024",f"{.020+rg:.14g}")
            if os.name=="nt":s=s.replace("int main(void)","int main(void)")
            binary=f.with_name("interlock_replay"+(".exe" if os.name=="nt" else ""))
            cfile=f.with_name("route_control.c");cfile.write_text(s);ccompile(cfile,binary)
            with (a.out/"firmware_cases.csv").open("w") as out:
                ret=subprocess.run([str(binary)],stdout=out,capture_output=False)
            print("firmware exit",ret.returncode)
            continue
        else:raise ValueError("Unknown study "+suite)
        real=subprocess.run
        def wrapped(cmd,*va,**kw):
            if not isinstance(cmd,(tuple,list)) or Path(str(cmd[0])).stem not in ("ngspice","ngspice_con"):return real(cmd,*va,**kw)
            d=Path(kw.get("cwd") or Path.cwd())
            if kw.get("input") is not None:
                circ=kw.pop("input");src=None
            else:
                src=(d/cmd[-1]).resolve();circ=src.read_bytes().decode("latin-1")
            if reroute:
                circ=apply(circ,{**p,"guard_exact":suite in ("curves","threshold")})
                # Retain exact ngspice input including every routed element.
                # Preserve the last converged firmware command iteration.
                if src is None:name="edge_"+hashlib.sha256(circ.encode("latin-1")).hexdigest()[:14]+".cir"
                elif src.name=="case.cir":name=src.parent.name+".cir"
                else:name=src.name
                save=a.work/"routed_fixtures"/suite/name
                save.parent.mkdir(exist_ok=True,parents=True);save.write_bytes(circ.encode("latin-1"))
            # Convert model includes only; binary/ASCII outfile names remain unchanged.
            def inc(m):
                path=m[2].strip().strip('"')
                if os.path.isabs(path) and Path(path).exists():return m[1]+'"'+Path(path).as_posix()+'"'
                return m.group(0)
            circ=re.sub(r"^(\.include\s+)([^\n]+)",inc,circ,flags=re.M|re.I)
            if (d/".spiceinit").is_file() and os.name=="nt" and not (d/"spice.rc").exists():shutil.copyfile(d/".spiceinit",d/"spice.rc")
            fd,name=tempfile.mkstemp(suffix=".cir",dir=d);os.close(fd);fp=Path(name)
            try:
                fp.write_bytes(circ.encode("latin-1"))
                cmd=[a.ngspice,*cmd[1:]]
                if src is None:cmd.append(str(fp))
                else:cmd[-1]=str(fp)
                if kw.get("text"):kw.setdefault("errors","replace")
                return real(cmd,*va,**kw)
            finally:fp.unlink(missing_ok=True)
        for out in files:(f.parent/out).unlink(missing_ok=True)
        sys.argv=[str(f),*args];sys.path.insert(0,str(f.parent));os.chdir(f.parent)
        with patch.object(subprocess,"run",wrapped):
            exec(compile(s,str(f),"exec"),{"__file__":str(f),"__name__":"__main__","ccompile":ccompile})
        for out in files:
            generated=f.parent/out
            if not generated.is_file() or generated.stat().st_size==0:raise ValueError("No new result: "+out)
            shutil.copyfile(generated,a.out/out)
        if suite=="sequence":
            for src in (b/"precharge/sequenced").glob("*_typ_normal_PA/waveforms.csv"):
                save=a.out/"precharge_waveforms"/(src.parent.name+".csv")
                save.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,save)
        print("Saved",suite,files,flush=True)
if __name__=="__main__":main()
