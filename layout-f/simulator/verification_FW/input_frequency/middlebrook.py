"""Screen the routed filter and verify the limiting three-impedance circuits in ngspice."""
from dataclasses import asdict
from pathlib import Path
from zipfile import ZipFile
import csv
import json
import os
import subprocess
import sys

import numpy as np

HERE=Path(__file__).resolve().parent
SIM=HERE.parents[1]/"simulation_FW"
sys.path.insert(0,str(SIM))
from run import config, setup, csvout
from middlebrook_network import networks, impedances, passive_deck, plant_states, twoport


def state_circuit(state, osc, prefix, null_output):
    J,Bh,Bv,C,Ix,Ih,Iv=state
    tag=lambda k: prefix+k
    ref=lambda k:f"v({tag(k)})"
    weighted=lambda r:" ".join(f"{n:+.17g}*{ref('x'+str(i))}" for i,n in enumerate(r))
    lines=[f"V{tag('src')} {tag('port')} 0 DC 0 AC 1"]
    # A high-gain voltage source moves the independent control port until Cx
    # is effectively zero. The power circuit retains its operating load.
    if null_output:
        lines += [f"E{tag('drive')} {tag('cmd')} 0 {tag('out')} 0 -1e8"]
    else:
        lines += [f"V{tag('drive')} {tag('cmd')} 0 0"]
    lines += [f"B{tag('output')} {tag('out')} 0 V=({weighted(C)})"]
    for i,vector in enumerate(J):
        xi=tag('x'+str(i)); a=tag('a'+str(i))
        lines += [f"B{a} {a} 0 V=({weighted(vector)} {Bh[i]:+.17g}*{ref('cmd')} {Bv[i]:+.17g}*{ref('port')})",
                  f"T{xi} {a} 0 {xi} 0 Z0=1 TD={1/osc:.17g}",f"R{xi} {xi} 0 1"]
    lines += [f"B{tag('sink')} {tag('port')} 0 I=({weighted(Ix)} {Ih:+.17g}*{ref('cmd')} {Iv:+.17g}*{ref('port')})"]
    return lines


def native(args, name, voltage, network, p, models, osc):
    d=args.evidence/"native"/name;d.mkdir(exist_ok=True,parents=True)
    circuit=[f"Layout FW | Middlebrook injection | {voltage} V | {name}",f"* PCB {p['board_sha256']}",
             "* 1 A injected from AC ground into filter output. Main source AC-shorted.",*passive_deck(voltage,network,p),"Itest 0 bus DC 0 AC 1"]
    for state, tag in zip(models, ("c","d")):
        for nul,op in ((False,"h"),(True,"n")):
            circuit.extend(state_circuit(state,osc,tag+op,nul))
    circuit += [".options reltol=1e-8", ".control", "set wr_singlescale", "set numdgt=14",
                f"ac dec 300 10 {osc/10:.12g}",
                "let zdh=-1/i(Vchsrc)", "let znh=-1/i(Vcnsrc)",
                "let zdd=-1/i(Vdhsrc)", "let znd=-1/i(Vdnsrc)",
                "wrdata response.dat v(bus) zdh znh zdd znd v(cnout) v(dnout)",
                "quit",".endc",".end"]
    (d/"case.cir").write_text("\n".join(circuit)+"\n",encoding="ascii")
    finished=subprocess.run([args.ngspice,"-b","-o","run.log","case.cir"],cwd=d,capture_output=True,check=True)
    a=np.loadtxt(d/"response.dat");z=a[:,1::2]+1j*a[:,2::2]
    ref0=impedances(a[:,0],voltage,network,p)
    zdc,znc=twoport(models[0],a[:,0],osc);zdd,znd=twoport(models[1],a[:,0],osc)
    ref=np.column_stack((ref0,zdc,znc,zdd,znd))
    errors=np.max(np.abs(20*np.log10(abs(z[:,:5]/ref))),axis=0)
    null=np.max(np.abs(z[:,5:]))
    if np.max(errors)>.012 or null>1e-4:
        raise ValueError(f"{name} native/null verification {errors} dB, {null} V/V")
    return a[:,0],z,errors,null


def run():
    import argparse
    local=argparse.ArgumentParser(add_help=False)
    local.add_argument("--evidence-dir",type=Path,default=HERE)
    options,remaining=local.parse_known_args()
    sys.argv[1:]=remaining
    a=config();p,master=setup(a)
    a.evidence=options.evidence_dir.resolve()
    a.evidence.mkdir(exist_ok=True,parents=True)
    study=master/"layout_e_input_filter_study/control";sys.path.insert(0,str(study))
    import coupled_loop as cl
    lib=a.work/"middlebrook_controller_sources"
    if not (lib/"sampled_corners.csv").exists():
        with ZipFile(cl.ARCHIVE) as ar: ar.extractall(lib)
    sys.path.insert(0,str(lib/"input/control_analysis/mini3_60v_mitigation/control"))
    # The archived controller also has a module named run. Local helpers above
    # have already been bound; give the controller its original import path.
    sys.modules.pop("run",None)
    sys.argv.extend(("--course","--physical"));import series_loop as mdl
    table=lambda file:list(csv.DictReader(file.open()))
    cases=table(lib/"sampled_corners.csv");base=table(mdl.src)
    rnew=p["bridge_delta"]["R_ohm"]; filters=networks(cl,p)
    detail=[];minimum={};typ={};qcache={}; counts={40:0,50:0,60:0}
    for i,case in enumerate(cases):
        raw=base[int(case["row"])];v=int(case["line_V"]);amps=float(raw["load"]);osc=float(case["oscillator_Hz"])
        rr=float(case["routed_R_ohm"])+rnew
        args=(v,*[float(raw[k]) for k in ("lo","lm","cscale","esrscale")],raw["duty"],float(case["slope_A_usec"]),
              amps,float(case["width_offset_ns"]),osc,float(case["pair_diode_drop_V"])+rr*amps*cl.NTR,
              float(case["pair_dynamic_R_ohm"])+rr)
        states=plant_states(args,mdl,cl); f=np.geomspace(10,osc/10,720)
        zdc,znc=twoport(states[0],f,osc);zdd,znd=twoport(states[1],f,osc)
        if np.max(np.abs(20*np.log10(abs(znc/znd))))>.001:
            raise ValueError("Current and duty null ports disagree")
        for net in filters:
            key=(v,osc,net.name)
            if key not in qcache:qcache[key]=impedances(f,v,net,p)
            zo=qcache[key]; counts[v]+=1
            for kind,ztest in (("current-command held",zdc),("output nulled",znc),("duty held",zdd)):
                gap=20*np.log10(abs(ztest/zo));j=int(np.argmin(gap));index=(v,kind)
                now=(float(gap[j]),float(f[j]),i,net,args,float(abs(zo[j])),float(abs(ztest[j])))
                if index not in minimum or now[0]<minimum[index][0]:minimum[index]=now
    for v in (40,50,60):
        rr=.034115562638724006+rnew;osc=200000.
        args=(v,12.,519.4,1.,1.,"real",.24009603841536617,5.,0.,osc,.45+rr*5*cl.NTR,.14+rr)
        default=next(n for n in filters if n.name=="final_6.8uH_30uF_nom")
        typ[v]=(default,args)
    summary=[]; checked=[];plots={}
    from scipy.optimize import minimize_scalar
    for v in (40,50,60):
        requested=[("nominal_5A",None,*typ[v])]
        for kind in ("output nulled","current-command held","duty held"):
            gap,hz,num,net,params,zo,zz=minimum[(v,kind)]
            fixed=plant_states(params,mdl,cl)
            def at_frequency(test_hz):
                fs=np.array([test_hz]); zo=abs(impedances(fs,v,net,p)[0])
                state=fixed[1] if kind=="duty held" else fixed[0]
                which=1 if kind=="output nulled" else 0
                zz=abs(twoport(state,fs,params[9])[which][0])
                return 20*np.log10(zz/zo),zo,zz
            opt=minimize_scalar(lambda w:at_frequency(w)[0],method="bounded",
                bounds=(max(10,hz*.98),min(params[9]/10,hz*1.02)),options={"xatol":1e-5})
            hz=opt.x;gap,zo,zz=at_frequency(hz)
            label={"output nulled":"ZN","current-command held":"ZDcmd","duty held":"ZDduty"}[kind]
            summary.append(dict(line_V=v,condition=kind,minimum_separation_dB=gap,frequency_Hz=hz,
                       filter_output_ohm=zo,converter_impedance_ohm=zz,load_A=params[7],oscillator_Hz=params[9],
                       filter_corner=net.name,plant_index=num,tested_filter_plant_pairs=counts[v]))
            requested.append((label,num,net,params))
        for label,i,net,params in requested:
            tag=f"{v}V_{label}"; states=plant_states(params,mdl,cl)
            f,z,err,nerr=native(a,tag,v,net,p,states,params[9])
            checked.append(dict(case=tag,filter=net.name,plant=i,load_A=params[7],clock_Hz=params[9],
                                filter_difference_dB=err[0],ZD_command_difference_dB=err[1],ZN_command_difference_dB=err[2],
                                ZD_duty_difference_dB=err[3],ZN_duty_difference_dB=err[4],max_nulled_output_V_per_V=nerr))
            for j in np.unique(np.r_[np.arange(0,len(f),5),len(f)-1]):
                detail.append(dict(case=tag,line_V=v,load_A=params[7],Hz=f[j],Zo_ohm=abs(z[j,0]),
                   ZD_command_ohm=abs(z[j,1]),ZN_ohm=abs(z[j,2]),ZD_duty_ohm=abs(z[j,3]),
                   ZD_command_phase_deg=np.angle(z[j,1],deg=True),ZN_phase_deg=np.angle(z[j,2],deg=True),
                   ZD_duty_phase_deg=np.angle(z[j,3],deg=True),Zo_phase_deg=np.angle(z[j,0],deg=True)))
            plots[(v,label)]=(f,z,params[7])
    for rows in (summary,detail,checked):
        for row in rows:row["board_sha256"]=p["board_sha256"]
    csvout(a.evidence/"three_impedance_limits.csv",summary);csvout(a.evidence/"three_impedance_sweep.csv",detail)
    csvout(a.evidence/"three_impedance_native_validation.csv",checked)
    import matplotlib;matplotlib.use("Agg");import matplotlib.pyplot as plt
    for port,index,caption in (("command",1,"fixed peak-current command"),("duty",3,"fixed duty")):
        fig,axes=plt.subplots(2,3,figsize=(11.2,6.1),sharex=True,layout="constrained")
        for j,v in enumerate((40,50,60)):
            cat="ZDcmd" if port=="command" else "ZDduty"
            pick=min(("ZN",cat),key=lambda lab:min(x["minimum_separation_dB"] for x in summary if x["line_V"]==v and
                     x["condition"]==({"ZN":"output nulled","ZDcmd":"current-command held","ZDduty":"duty held"}[lab])))
            for axis,key in zip(axes[:,j],("nominal_5A",pick)):
                f,z,amps=plots[v,key]
                for k,color,title in ((0,"#007178","|Zo| filter"),(2,"#99582d","|ZN| output null"),(index,"#465b8c","|ZD| "+caption)):
                    axis.loglog(f,np.abs(z[:,k]),lw=1.4,color=color,label=title)
                zn=np.abs(z[:,2]); zd=np.abs(z[:,index]); zo=np.abs(z[:,0])
                limiting=np.minimum(zn,zd); mi=int(np.argmin(limiting/zo))
                gap=20*np.log10(limiting[mi]/zo[mi])
                axis.vlines(f[mi],zo[mi],limiting[mi],color="#20252d",linestyle=":",lw=1.15)
                axis.scatter([f[mi],f[mi]],[zo[mi],limiting[mi]],s=10,color="#20252d",zorder=4)
                axis.text(.025,.055,f"{gap:.2f} dB at {f[mi]/1000:.3f} kHz",transform=axis.transAxes,fontsize=8,
                          bbox=dict(facecolor="white",edgecolor="none",alpha=.92,pad=2))
                axis.grid(alpha=.22);axis.set_title(f"{v} V, {amps:g} A · "+("nominal" if key=="nominal_5A" else "limiting corner"),fontsize=10)
        for ax in axes[1,:]:ax.set_xlabel("Frequency (Hz)")
        for ax in axes[:,0]:ax.set_ylabel("Impedance magnitude (Ω)")
        fig.legend(*axes[0,0].get_legend_handles_labels(),loc="outside lower center",ncol=3,frameon=False)
        fig.suptitle("Layout FW · "+p["board_sha256"][:8]+" · "+caption+"\n"
                     "Positive test voltage at bridge VIN relative to AGND · positive current enters converter",fontsize=12)
        fig.savefig(a.evidence/f"FW_three_impedances_{port}.png",dpi=180);plt.close(fig)
    print(summary,flush=True)


if __name__=="__main__":run()
