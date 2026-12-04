"""Compute the bridge's input impedance with both finite optical loops active."""
import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile
from functools import lru_cache

import numpy as np
from phase_band import HERE, ROOT, FAMILIES, FIXED_FAMILIES, FREQ, read, write, load_fixture, gain_range

sys.path.insert(0,str(HERE.parent/"input_frequency"))
from middlebrook_network import networks, impedances, plant_states
from middlebrook import state_circuit


def interpolate(f,old,values):
    return np.exp(np.interp(np.log(f),np.log(old),np.log(abs(values)))+
                  1j*np.interp(np.log(f),np.log(old),np.unwrap(np.angle(values))))


def powers(state,f,osc):
    J,Bh,Bv,C,Ix,Ih,Iv=state
    z=np.exp(2j*np.pi*f/osc)
    m=np.linalg.solve(z[:,None,None]*np.eye(len(C))-J,np.broadcast_to(np.column_stack((Bh,Bv)),(len(f),len(C),2)))
    gh,gv=(m.transpose(0,2,1)@C).T
    ih,iv=(m.transpose(0,2,1)@Ix).T
    return gh,gv,Ih+ih,Iv+iv


def prep(work):
    study=work/"inputs/layout_e_input_filter_study/control"
    sys.path.insert(0,str(study))
    import coupled_loop as cl
    lib=work/"closed_impedance_sources"
    if not (lib/"sampled_corners.csv").is_file():
        with ZipFile(cl.ARCHIVE) as ar:ar.extractall(lib)
    sys.path.insert(0,str(lib/"input/control_analysis/mini3_60v_mitigation/control"))
    sys.modules.pop("run",None)
    sys.argv.extend(("--physical","--course"))
    import series_loop as mdl
    return cl,mdl,read(lib/"sampled_corners.csv"),read(mdl.src)


def validate(a,native,out,stage,idx,opt,bias,spec,gain,net,v,p,mdlK,ref):
    """Stimulate bus by one volt in native ngspice and read its actual source current."""
    ctr,pole,stack,sign=spec
    h=native(*spec,1,bias)
    case_dir=native.folder/f"{ctr:g}_{pole:g}_{stack}_{sign}_1_{bias:g}"
    temp=(100,75,50,25,0,-40,-55)
    mode=1 if opt<8 else temp[opt-8]
    circuit=(case_dir/f"slope{mode}.cir").read_text()
    if 1<=opt<=7:
        led=float(np.load(case_dir/"fixed_native.npz")["led"])
        g=gain_range(led)[opt-1]
        old=next(x for x in circuit.splitlines() if x.startswith("Bopto0 "))
        circuit=circuit.replace(old,old.replace("Bopto0 opto0","Braw oraw")+
             f"\nCslope oraw gac 1\nRslope gac 0 1G\nBopto0 opto0 0 V=V(oraw)+({g:.14g}-1)*V(gac)")
    circuit=circuit[:circuit.index(".control")]
    circuit=re.sub(r"(?m)^(Vtest actest|Cac actest)[^\n]*\n","",circuit)
    circuit=circuit.replace("Vdcj2 out actest","Vdcj2 out zout")
    state,osc=stage
    lines=state_circuit(state,osc,"z",False)
    lines=[x for x in lines if not x.startswith("Vzdrive ")]
    circuit+="\n"+"\n".join(lines)+f"""
Ccmdblock vcommand acactual 1
Rblock acactual 0 1G
Ephysicalctrl zdelay 0 acactual 0 {1/(gain*mdlK):.15g}
Tcmdtransport zdelay 0 zcmd 0 z0=1 td=400n
Rcmdmatch zcmd 0 1
.control
op
set wr_singlescale
set numdgt=12
ac dec 400 10 {osc/10:.12g}
wrdata zin.dat -1/i(Vzsrc)
quit
.endc
.end
"""
    out.mkdir(exist_ok=True,parents=True)
    inc=re.search(r'(?m)^\.include "([^"]+)"',circuit)
    if not inc:raise ValueError("Missing selected optical reference model")
    shutil.copyfile(inc[1],out/"TL431_native.lib")
    circuit=circuit.replace(inc[0],'.include "TL431_native.lib"')
    (out/"case.cir").write_text(circuit)
    for fn in (".spiceinit","spice.rc"):shutil.copyfile(HERE/"seeds"/fn,out/fn)
    subprocess.run([str(a.ngspice.resolve()),"-b","-o","native.log","case.cir"],cwd=out,check=True,stdout=subprocess.DEVNULL)
    data=np.loadtxt(out/"zin.dat")
    f=data[:,0];Z=data[:,1]+1j*data[:,2]
    gh,gv,ih,iv=powers(state,f,osc)
    response=interpolate(f,FREQ,h[opt])*np.exp(-2j*np.pi*f*400e-9)/(gain*mdlK)
    exact=1/(iv+ih*response*gv/(1-response*gh))
    zo=impedances(f,v,net,p)
    gap=20*np.log10(abs(Z/zo));k=int(np.argmin(gap))
    error=20*np.log10(abs(Z/exact));phi=np.angle(Z/exact,deg=True)
    if max(abs(error))>.065:raise ValueError((out,"Native and sampled Z disagree beyond 0.065 dB",max(abs(error))))
    return dict(case_index=idx,input_V=v,model=(FAMILIES+FIXED_FAMILIES)[opt],frequency_Hz=f[k],
                native_gap_dB=gap[k],screen_gap_dB=ref,maximum_magnitude_difference_dB=max(abs(error)),
                maximum_phase_difference_deg=max(abs(phi)),source_network=net.name)


def main(a):
    work=a.work.resolve();p=json.loads(a.routed.read_text(encoding="utf-8-sig"))
    cl,mdl,cases,table=prep(work)
    filters=networks(cl,p)
    run=HERE/"phase_band"/a.output
    settings=tuple(a.network)
    extra=a.extra.read_text() if a.extra else ""
    native=load_fixture(work,str(a.ngspice.resolve()),settings,True,a.shelf,a.feedforward,extra,j2=a.j2,tl431=a.tl431,precision_nF=a.precision_nf)
    names=FAMILIES+FIXED_FAMILIES
    @lru_cache(maxsize=32)
    def filter_values(v,osc):
        f=np.geomspace(10,osc/10,900)
        return f,np.array([impedances(f,v,n,p) for n in filters])
    @lru_cache(maxsize=256)
    def optics(osc,spec,bias):
        f=np.geomspace(10,osc/10,900)
        return np.array([interpolate(f,FREQ,x) for x in native(*spec,1,bias)])
    bounds={};pick={};allrows=[];plot=[]
    def evaluate(v,par,net_indices,num,gain,spec,nominal=False):
        _,_,_,_,_,_,_,amps,_,osc,*_=par
        f,zo_grid=filter_values(v,osc)
        state=plant_states(par,mdl,cl)[0]
        mdl.fgrid=f
        _,b,_=mdl.plant(*par)
        center=1.25+100/610
        bias=center+gain*(b-center)
        low=math.floor(bias/.05)*.05
        t=(bias-low)/.05
        ctrl=(1-t)*optics(osc,spec,round(low,3))+t*optics(osc,spec,round(low+.05,3))
        controller=ctrl*np.exp(-2j*np.pi*f*400e-9)/(gain*mdl.K)
        gh,gv,ih,iv=powers(state,f,osc)
        L=-gh*controller
        Yin=iv+ih*controller*gv/(1+L)
        Z=1/Yin
        if np.max(Yin[:,0].real)>=0:raise ValueError("Expected regulated negative incremental input resistance near DC")
        # Test all optical models against every physical filter, storing the weakest specimen per pair.
        worst_opt=np.argmin(abs(Z),axis=0)
        hz=np.arange(len(f))
        minz=abs(Z[worst_opt,hz])
        for ni in net_indices:
            zo=zo_grid[ni]
            margin=20*np.log10(minz/abs(zo));k=int(np.argmin(margin));idx=int(worst_opt[k])
            record=dict(input_V=v,load_A=amps,oscillator_Hz=osc,case_index=num,source_filter=filters[ni].name,
                        frequency_Hz=f[k],Zo_ohm=abs(zo[k]),Zin_closed_ohm=abs(Z[idx,k]),gap_dB=margin[k],
                        minor_loop_deg=np.angle(zo[k]/Z[idx,k],deg=True),optical_model=names[idx],
                        CTR_anchor=spec[0],pole_Hz=spec[1],command_V=bias,board_sha256=p["board_sha256"])
            if not nominal:allrows.append(record)
            if not nominal and (v not in bounds or record["gap_dB"]<bounds[v]["gap_dB"]):
                bounds[v]=record
                pick[v]=(state,osc,num,idx,bias,spec,gain,ni,np.copy(f),np.copy(zo),np.copy(Z[idx]))
            if nominal:
                # The fixed room curve uses index 11; all 15 were tested above at this operating point.
                for j in range(len(f)):
                    plot.append(dict(input_V=v,case="5 A nominal",load_A=amps,Hz=f[j],
                         Zo_ohm=abs(zo[j]),Zin_closed_ohm=abs(Z[11,j]),minor_loop_deg=np.angle(zo[j]/Z[11,j],deg=True)))
    for i,case in enumerate(cases):
        row=table[int(case["row"])];v=int(case["line_V"]);amps=float(row["load"]);osc=float(case["oscillator_Hz"])
        rr=float(case["routed_R_ohm"])+p["bridge_delta"]["R_ohm"]
        par=(v,*[float(row[k]) for k in ("lo","lm","cscale","esrscale")],row["duty"],float(case["slope_A_usec"]),
             amps,float(case["width_offset_ns"]),osc,float(case["pair_diode_drop_V"])+rr*amps*cl.NTR,float(case["pair_dynamic_R_ohm"])+rr)
        spec=(float(row["ctr"]),float(row["pole_Hz"]),int(row["ac_stack"]),int(row["lead_tolerance_sign"]))
        evaluate(v,par,range(len(filters)),i,float(row["gain_factor"]),spec)
    assert len(allrows)==19926,len(allrows)
    validation=[]
    for v in (40,50,60):
        rr=.034115562638724006+p["bridge_delta"]["R_ohm"]
        par=(v,12.,519.4,1.,1.,"real",.24009603841536617,5.,0.,200000.,.45+rr*5*cl.NTR,.14+rr)
        nominal_filter=next(i for i,f in enumerate(filters) if f.name=="final_6.8uH_30uF_nom")
        evaluate(v,par,[nominal_filter],-1,1.,(.9,16000,0,1),True)
        state,osc,num,idx,bias,spec,gain,ni,f,zo,zin=pick[v]
        for j in range(len(f)):plot.append(dict(input_V=v,case="minimum separation",load_A=bounds[v]["load_A"],Hz=f[j],
                         Zo_ohm=abs(zo[j]),Zin_closed_ohm=abs(zin[j]),minor_loop_deg=np.angle(zo[j]/zin[j],deg=True)))
        validation.append(validate(a,native,run/"closed_input_native"/f"{v}V",(state,osc),num,idx,bias,spec,gain,
                                   filters[ni],v,p,mdl.K,bounds[v]["gap_dB"]))
    write(run/"closed_input_all.csv",allrows);write(run/"closed_input_bounds.csv",list(bounds.values()))
    write(run/"closed_input_curves.csv",plot);write(run/"closed_input_native_validation.csv",validation)
    import matplotlib;matplotlib.use("Agg");import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,3,figsize=(10.8,5.8),sharex=True,layout="constrained")
    for j,v in enumerate((40,50,60)):
        for ax,which in zip(axes[:,j],("5 A nominal","minimum separation")):
            group=[r for r in plot if r["input_V"]==v and r["case"]==which]
            f=np.array([r["Hz"] for r in group]);zo=np.array([r["Zo_ohm"] for r in group]);zin=np.array([r["Zin_closed_ohm"] for r in group])
            ax.loglog(f,zin,color="#315981",label="Converter input");ax.loglog(f,zo,color="#BA692F",label="Filter output")
            k=np.argmin(zin/zo);ax.vlines(f[k],zo[k],zin[k],"#444",ls=":",lw=1)
            ax.set_title(f"{v} V · {which}",fontsize=10);ax.grid(alpha=.22)
            ax.text(.025,.055,f"{20*np.log10(zin[k]/zo[k]):.2f} dB at {f[k]/1000:.2f} kHz",transform=ax.transAxes,fontsize=8)
    for ax in axes[1]:ax.set_xlabel("Frequency (Hz)")
    for ax in axes[:,0]:ax.set_ylabel("Magnitude (Ω)")
    fig.legend(*axes[0,0].get_legend_handles_labels(),loc="outside lower center",ncol=2,frameon=False)
    fig.suptitle("Layout FW · finite closed-loop bridge input impedance\n"+p["board_sha256"][:12]+" · VIN to AGND · Type II and precision loop active",fontsize=12)
    fig.savefig(run/"closed_input_impedance.png",dpi=180);plt.close(fig)
    print(list(bounds.values()),validation)


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    q.add_argument("--ngspice",type=Path,required=True);q.add_argument("--work",type=Path,required=True)
    q.add_argument("--network",nargs=4,type=float,required=True);q.add_argument("--shelf",nargs=2,type=float,action="append",default=[])
    q.add_argument("--feedforward",nargs=2,type=float,action="append",default=[]);q.add_argument("--extra",type=Path)
    q.add_argument("--routed",type=Path,default=ROOT/"simulation_FW/routed.json");q.add_argument("--j2",type=float,default=12)
    q.add_argument("--tl431",type=Path);q.add_argument("--output",required=True)
    q.add_argument("--precision-nf",type=float,default=10)
    main(q.parse_args())
