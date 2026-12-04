"""Plot the actual Wurth winding voltage and connector/catch currents."""
from pathlib import Path
import numpy as np
from run import csvout, HOME
from summarize import rows

def export(out):
    import matplotlib;matplotlib.use("Agg");import matplotlib.pyplot as plt
    wave=out/"plug_waveforms"
    if not wave.is_dir():return
    choices=[]
    for label,metric in (("Highest connector current","peak_A"),("Highest winding voltage","LCON_max_V")):
        p=next(wave.glob(f"60_*_{metric}_0.12ns.csv"),None)
        if p:choices.append((label,p))
    if len(choices)==2:
        fig,axes=plt.subplots(2,2,figsize=(9,5.1),sharex=True,layout="constrained")
        for col,(label,path) in enumerate(choices):
            w=np.genfromtxt(path,delimiter=",",names=True)
            t=w["time_s"]*1e9
            for colname,title,style,color in (("LCON1_V","LCON1 pin 1 − pin 2","-","#007178"),("J1_V","J1 to AGND","--","#7d5c94"),("bus_V","Bridge bus",":","#b67631")):
                axes[0,col].plot(t,w[colname],style,lw=1.15,label=title,color=color)
            for colname,title,style,color in (("J1_A","Connector","-","#365787"),("ES3D_A","ES3D RAW → pin 1","--","#b65e35")):
                axes[1,col].plot(t,w[colname],style,lw=1.15,label=title,color=color)
            axes[0,col].set_title(label);axes[1,col].set_xlabel("Time after 60 V connection (ns)")
            for ax in axes[:,col]:ax.set_xlim(0,800);ax.grid(alpha=.2)
        axes[0,0].set_ylabel("Voltage (V)");axes[1,0].set_ylabel("Current (A)")
        for ax in axes[:,1]:ax.legend(frameon=False,fontsize=8)
        fig.suptitle("Layout FW · c641c32b · 60 V discharged connection with a 10 ns source edge",fontsize=11)
        fig.savefig(out/"plug_in_differential_and_current.png",dpi=180);plt.close(fig)
    if not (out/"historic_60V_corners.csv").is_file():return
    historical=rows(out/"historic_60V_corners.csv")
    base=rows(HOME/"source/Layout_F_historic_corners.csv")
    table=[]
    fig,axes=plt.subplots(2,2,figsize=(9,5.1),sharex=True,layout="constrained")
    for j,key in enumerate(("104p71V_winding","9p01A_input")):
        baseline=next(q for q in base if q["key"]==key)
        table.append(dict(test=key,board="Released F",parameter_case="original Coilcraft model",source_rise_ns=10,
                          lead_nH=baseline["lead_nH"],LCON_uH=baseline["LCON_uH"],LCON_pF=baseline["LCON_pF"],
                          LCON_plus_V=baseline["lcon_max"],LCON_minus_V=baseline["lcon_min"],J1_peak_A=baseline["peak"],
                          duration_abs_gt_60V_ns=baseline["lcon_over60_s"]*1e9))
        for variant,caption,linestyle,clr in (("legacy_exact_outside_WE_range","Prior circuit values","--","#8c648f"),
                                               ("mapped_WE_in_range","In-range Wurth corner","-","#007178")):
            rec=next(r for r in historical if r["selected_for"]==key+"_"+variant and r["timestep_ns"]==.12)
            table.append(dict(test=key,board="Layout FW",parameter_case=variant,source_rise_ns=10,lead_nH=rec["lead_nH"],
                              LCON_uH=rec["first_L_uH"],LCON_pF=rec["first_Cp_pF"],LCON_plus_V=rec["LCON_max_V"],
                              LCON_minus_V=rec["LCON_min_V"],J1_peak_A=rec["peak_A"],
                              duration_abs_gt_60V_ns=rec["t_above_60V_s"]*1e9,
                              duration_abs_gt_250V_ns=rec["t_above_250V_s"]*1e9))
            w=np.genfromtxt(wave/(rec["case"]+".csv"),delimiter=",",names=True);t=w["time_s"]*1e9
            axes[0,j].plot(t,w["LCON1_V"],linestyle,color=clr,lw=1.2,label=caption)
            axes[1,j].plot(t,w["J1_A"],linestyle,color=clr,lw=1.2)
        axes[0,j].set_title(("Former winding-voltage corner, 300 nH","Former current corner, 100 nH")[j])
        axes[1,j].set_xlabel("Time after 60 V connection (ns)")
        for ax in axes[:,j]:ax.set_xlim(0,600);ax.grid(alpha=.22)
    axes[0,0].set_ylabel("LCON1 differential (V)");axes[1,0].set_ylabel("J1 current (A)")
    axes[0,1].legend(frameon=False,fontsize=8)
    fig.suptitle("Layout FW · c641c32b · former Layout F 60 V test conditions",fontsize=11)
    fig.savefig(out/"historic_corners_routed_FW.png",dpi=180);plt.close(fig)
    csvout(out/"historic_corner_comparison.csv",table)
