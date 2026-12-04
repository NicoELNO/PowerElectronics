"""Report both loops by load/CTR and publish the limiting impedance sweep."""
import numpy as np
from run import csvout

def export(out, data, cases, plants):
    rows=data["protected_corners"]
    def device(r):
        return plants[int(cases[int(r["case_index"])]["row"])]
    details=[]
    for v in (40,50,60):
        group=[r for r in rows if r["vin"]==v]
        for load in (1.5,2.5,5.):
            batch=[r for r in group if r["load"]==load]
            for name,subset in (("all tested CTR",batch),("weak CTR 0.4",[r for r in batch if abs(float(device(r)["ctr"])-.4)<.00001])):
                if not subset:continue
                for loop,phase,fc in (("Type II","fast_PM_deg","fc_Hz"),("precision with fast loop closed","slow_PM_deg","slow_fc_Hz")):
                    limiting=min(subset,key=lambda r:r[phase])
                    part=device(limiting)
                    details.append(dict(line_V=v,load_A=load,opto_subset=name,return_ratio=loop,
                        unity_Hz=limiting[fc],phase_margin_deg=limiting[phase],clock_Hz=limiting["osc"],
                        source_case=limiting["name"],case_index=limiting["case_index"],CTR=part["ctr"],
                        opto_pole_Hz=part["pole_Hz"],tested_cases=len(subset)))
    csvout(out/"loop_by_load_and_CTR.csv",details)
    if "protected_impedance" not in data:return
    import matplotlib;matplotlib.use("Agg");import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,3,figsize=(10.5,3.55),sharey=True,layout="constrained")
    points=[]
    for ax,v in zip(axes,(40,50,60)):
        g=[r for r in data["protected_impedance"] if r["vin"]==v]
        winner=max((r for r in rows if r["vin"]==v),key=lambda r:r["ratio_max"])
        match=[r for r in g if r["name"]==winner["name"] and r["index"]==winner["case_index"]]
        highest=max(match or g,key=lambda r:r["ratio_dB"])
        curve=[r for r in g if r["name"]==highest["name"] and r["index"]==highest["index"]]
        freq=[r["hz"] for r in curve]
        ax.loglog(freq,[r["Zout_Ohm"] for r in curve],color="#007178",label="Filter output")
        ax.loglog(freq,[r["Zin_Ohm"] for r in curve],color="#8c4c28",label="Converter input")
        ax.axvline(highest["hz"],color=".4",lw=.8,ls=":")
        ax.set(xlabel="Frequency (Hz)",title=f"{v} V",xlim=(300,50e3));ax.grid(alpha=.22)
        extrema=[("maximum impedance ratio",highest),("peak filter output impedance",max(curve,key=lambda q:q["Zout_Ohm"]))]
        if "Zout_at_ratio_ohm" in winner:
            extrema=[]
            for label,f,z,y in (("maximum impedance ratio",winner["ratio_at_Hz"],winner["Zout_at_ratio_ohm"],winner["Zin_at_ratio_ohm"]),
                                ("peak filter output impedance",winner["Zout_max_Hz"],winner["Zout_max_ohm"],winner["Zin_at_Zout_peak_ohm"])):
                extrema.append((label,dict(name=winner["name"],index=winner["case_index"],hz=f,Zout_Ohm=z,Zin_Ohm=y,ratio_dB=20*np.log10(z/y))))
        for label,r in extrema:
            points.append(dict(line_V=v,criterion=label,source_case=r["name"],index=r["index"],frequency_Hz=r["hz"],
                               filter_Zout_ohm=r["Zout_Ohm"],converter_Zin_ohm=r["Zin_Ohm"],
                               ratio_abs=r["Zout_Ohm"]/r["Zin_Ohm"],ratio_dB=r["ratio_dB"]))
    axes[0].set_ylabel("Magnitude (Ω)");axes[0].legend(frameon=False,fontsize=8)
    fig.suptitle("Layout FW · c641c32b · filter and finite-feedback converter at the bridge bus",fontsize=11)
    fig.savefig(out/"input_filter_and_converter_impedance.png",dpi=180);plt.close(fig)
    csvout(out/"impedance_resonance.csv",points)
    if "protected_spice_bode" not in data:return
    traces=data["protected_spice_bode"]
    fig,axes=plt.subplots(2,3,figsize=(11.1,5.55),sharex=True,layout="constrained")
    for col,v in enumerate((40,50,60)):
        for fam,label,c in (("nominal","5 A nominal","#4e607b"),("light_typical","1.5 A nominal","#007178"),
                            ("weak_rated","5 A weak CTR","#8a5178"),("weak_light","1.5 A weak CTR","#b2763c")):
            matched=[r for r in traces if r["vin"]==v and r["family"]==fam]
            for row,loop in enumerate(("fast","slow")):
                ax=axes[row,col];ax.semilogx([r["f_Hz"] for r in matched],[r[loop+"_dB"] for r in matched],
                                             label=label,c=c,lw=1)
        for ax in axes[:,col]:ax.axhline(0,color=".55",lw=.6);ax.grid(alpha=.22);ax.set_xlim(10,25000)
        axes[0,col].set_title(f"{v} V");axes[1,col].set_xlabel("Frequency (Hz)")
    axes[0,0].set_ylabel("Type II gain (dB)");axes[1,0].set_ylabel("Precision-loop gain (dB)")
    axes[0,2].legend(frameon=False,fontsize=7)
    fig.suptitle("Layout FW · c641c32b · injected response at nominal and low optocoupler gain",fontsize=11)
    fig.savefig(out/"load_and_opto_bode.png",dpi=180);plt.close(fig)
