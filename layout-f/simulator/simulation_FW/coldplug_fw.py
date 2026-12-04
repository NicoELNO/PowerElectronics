"""Verify connector current and both winding differential voltages on routed FW."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import csv
import sys
import re

from run import config, csvout, setup, spice
from routing import apply
from we_hcf import NOMINAL_PF, C_LIMITS_PF, L_LIMITS_UH


def build_case(factory, params, case, maxstep_ns=.75, waveform=False):
    line, edge, lead, inductance, capacitance, diode, shape = case
    gate_cap = 100 if shape=="typ" else 95
    deck=factory(line,edge,shape,False,gate_cap,lead).replace("Llead lead raw","Llead lead conn")
    guard=(f"Rfront conn front 4m\nLfront front raw {inductance:.15g}u\nCfront front raw {capacitance:.15g}p\n"
           f"Dfly raw conn dcatch\n.model dcatch D(Is=12n N=1.6 Rs=.028 Cjo={diode}p Vj=.8 M=.5 Tt=35n BV=200 IBV=1m)")
    deck=deck.replace("RB3 raw 0",guard+"\nRB3 raw 0")
    deck=deck.replace(".tran 10n 150u 0 3n",f".tran 2n 20u 0 {maxstep_ns}n")
    deck=deck.replace("quit\n.endc","meas tran max_conn max v(conn)\nmeas tran max_raw max v(raw)\nquit\n.endc")
    deck=apply(deck,{**params,"guard_exact":True,"measure_windings":True})
    if waveform:
        deck=deck.replace("quit\n.endc","set wr_singlescale\nset wr_vecnames\nwrdata wave.dat v_lcon v_lfil source v(conn) v(raw) i(Lcatch_pcb) v(bus)\nquit\n.endc")
    return deck


def main():
    args=config()
    params,source=setup(args)
    sys.path.insert(0,str(source/"layout_e_bypass_selection/precharge"))
    from hotplug import deck
    test_cases=list(product(args.lines,(.01,.1,1.),(20,100,300,1000),L_LIMITS_UH,
                            (C_LIMITS_PF[0],NOMINAL_PF,C_LIMITS_PF[1]),(70,190),("high",)))
    test_cases.extend(product(args.lines,(.01,.1,1.),(20,100,300,1000),(1.5,),(NOMINAL_PF,),(110,),("typ",)))

    def run_case(number,case,maxstep_ns=.75,peak="",waveform=False):
        line,edge,lead,inductance,capacitance,diode,shape=case
        slug=f"{line}_{number:03d}"+(f"_{peak}_{maxstep_ns:g}ns" if peak else "")
        dest=args.work/"cases"/("connection_refinement" if peak else "connection")/slug
        dest.mkdir(exist_ok=True,parents=True)
        (dest/"case.cir").write_text(build_case(deck,params,case,maxstep_ns,waveform),encoding="latin-1")
        ms=spice(args,dest,("peak","lcon_max","lcon_min","lfil_max","lfil_min","max_conn","max_raw","vds1","vds2","vgs1","vgs2"))
        raw_log=(dest/"run.log").read_text(encoding="latin-1")
        row=dict(case=slug,V=line,edge_us=edge,lead_nH=lead,first_L_uH=inductance,first_Cp_pF=capacitance,
                 ES3D_Cjo_pF=diode,device_corner=shape,Cgs_added_nF=100 if shape=="typ" else 95,
                 peak_A=ms["peak"],Vds_V=max(ms["vds1"],ms["vds2"]),Vgs_V=max(ms["vgs1"],ms["vgs2"]),
                 raw_peak_V=ms["max_raw"],J1_peak_V=ms["max_conn"],LCON_max_V=ms["lcon_max"],
                 LCON_min_V=ms["lcon_min"],LFIL_max_V=ms["lfil_max"],LFIL_min_V=ms["lfil_min"],
                 ES3D_max_A=ms["diode_max"],ES3D_min_A=ms["diode_min"],bus_max_V=ms["bus_max"],
                 bus_min_V=ms["bus_min"],J1_min_V=ms["min_conn"],J1_min_A=ms["min_jcurr"],
                 t_above_60V_s=ms["above60_s"],t_above_250V_s=ms["above250_s"],
                 timestep_ns=maxstep_ns,selected_for=peak)
        for field in ("lcon_max","lcon_min","peak"):
            found=re.search(r"^"+field+r"\s*=\s*[-+.\deE]+\s+at=\s*([-+.\deE]+)",raw_log,re.M)
            row[field+"_time_s"]=float(found[1])
        if waveform:
            import numpy as np
            data=np.loadtxt(dest/"wave.dat",skiprows=1)
            sample=np.unique(np.r_[np.arange(0, min(len(data),18000),5),np.arange(18000,len(data),60),
                                    np.argmax(data[:,1]),np.argmax(data[:,3])])
            output=args.out/"plug_waveforms"/(slug+".csv")
            output.parent.mkdir(exist_ok=True,parents=True)
            np.savetxt(output,data[sample],delimiter=",",header="time_s,LCON1_V,LFIL1_V,J1_A,J1_V,RAW_V,ES3D_A,bus_V",comments="")
        return row
    with ThreadPoolExecutor(args.workers) as pool:
        results=list(pool.map(lambda t:run_case(*t),enumerate(test_cases)))
    csvout(args.out/"final_edge_with_catch.csv",results)
    refinement=[]
    for v in args.lines:
        matching=[i for i,r in enumerate(results) if r["V"]==v]
        for column in ("peak_A","LCON_max_V","LCON_min_V","LFIL_max_V"):
            index=(min if column=="LCON_min_V" else max)(matching,key=lambda i:results[i][column])
            for step in (.375,.12):
                refinement.append(run_case(index,test_cases[index],step,column,step==.12 and v==60))
    csvout(args.out/"winding_timestep.csv",refinement)
    limits=[]
    for v in args.lines:
        for edge in (.01,.1,1.):
            batch=[r for r in results+refinement if r["V"]==v and r["edge_us"]==edge]
            row={"line_V":v,"edge_us":edge}
            for k in ("peak_A","LCON_max_V","LCON_min_V","LFIL_max_V","LFIL_min_V","Vds_V","Vgs_V","J1_peak_V"):
                r=(min if "_min_" in k else max)(batch,key=lambda x:x[k])
                row[k]=r[k];row[k+"_case"]=r["case"]
            limits.append(row)
    csvout(args.out/"winding_limits.csv",limits)
    if 60 in args.lines:
        legacy=[]
        for name,lead,old_l,new_l in (("104p71V_winding",300,1.8,1.725),("9p01A_input",100,1.08,1.275)):
            for variant,ind,cap in (("legacy_exact_outside_WE_range",old_l,30),("mapped_WE_in_range",new_l,C_LIMITS_PF[1])):
                case=(60,.01,lead,ind,cap,190,"high")
                for step in (.75,.375,.12):
                    tag=name+"_"+variant
                    legacy.append(run_case(600,case,step,tag,step==.12))
        csvout(args.out/"historic_60V_corners.csv",legacy)
    print("Completed",len(results),"hard connections and",len(refinement),"time-step refinements.",flush=True)

if __name__=="__main__":
    main()
