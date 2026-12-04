"""Summarize closed-loop, stress and loss simulations using measured run outputs."""
import argparse,csv,json,sys,zipfile
from pathlib import Path
import numpy as np
from run import HOME,csvout
LINES=(40,50,60)
def rows(p):
    with p.open(encoding="utf-8-sig",newline="") as fp:
        return [{k:num(v) for k,v in r.items()} for r in csv.DictReader(fp)]
def num(x):
    try:return float(x)
    except (ValueError,TypeError):return x
def calc_timing(records,p,reference=None):
    budget=1e9/204000-200
    h=40-(2*.390+2.5*(2*(.090-.038)+.034115562638724006))
    tref=4625.3*(200/204)*40/h*(12.0199+.020)/12
    rb=p["bypass_mohm"]*.001
    out=[]
    for v in LINES:
        group=[r for r in records if r["line_V"]==v]
        if len(group)<2:continue
        lo=max((r for r in group if r["excess_a"]<0),key=lambda r:r["width_ns"])
        hi=min((r for r in group if r["excess_a"]>0),key=lambda r:r["width_ns"])
        f=-lo["excess_a"]/(hi["excess_a"]-lo["excess_a"])
        iv=lambda k:lo[k]+f*(hi[k]-lo[k])
        ib=-iv("isource");mb=min(iv("bus_p"+str(i)) for i in range(194,200))
        r=dict(line_V=v,source_A=ib,J1_V=iv("j1_avg"),bus_V=iv("bus_avg"),min_active_bus_V=mb,required_ns=iv("width_ns"),direct_ns=budget-iv("width_ns"),
               bypass_loss_W=iv("ploss_bypass"),hot_LGUARD_drop_mV=ib*p["guard_mohm"],hot_pair_parallel_RPRE_drop_mV=ib*1000*rb*10/(10+rb),QB1_drop_mV=45,hot_LFIL_drop_mV=ib*p["filter_mohm"],bracket_low_A=lo["excess_a"],bracket_high_A=hi["excess_a"])
        if v==40:
            debit=39.961-mb
            dr=2.5*p.get("bridge_delta",{}).get("R_ohm",0)
            raw=budget-tref*h/(h-dr-debit)
            lower=next((x for x in (reference or []) if x["line_V"]==v),None)
            if lower:
                # Match impulse duration at the same effective active bus.
                # Rpri is already equal in both cases. The guard above handles
                # F primary ohms and input voltage; subtract only incremental
                # commutation width attributable to the extra PCB inductance.
                ratio=(mb-(40-h))/(lower["min_active_bus_V"]-(40-h))
                delta=max(0,iv("width_ns")*ratio-lower["required_ns"])
            else:delta=0
            r.update(bridge_inductance_debit_ns=delta,guarded_before_inductance_debit_ns=raw)
            r.update(guarded_ns=raw-delta,guarded_2p5A_ns=budget-delta-tref*h/(h-dr-(.045+2.5*(rb*10/(10+rb)+(p["filter_mohm"]+p["guard_mohm"])*.001)-.039)),
                     no_original_drop_credit_ns=budget-delta-tref*h/(h-dr-(40-mb)),guarded_survival_percent=100*(raw-delta)/14.46)
        out.append(r)
    return out
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",type=Path,default=HOME/"results");a.add_argument("--params",type=Path,default=HOME/"routed.json");args=a.parse_args()
    o=args.out;p=json.loads(args.params.read_text(encoding="utf-8-sig"));d={}
    for path in o.glob("*.csv"):d[path.stem]=rows(path)
    if "timing" in d:
        ref=calc_timing(d.get("commutation",[]),p)
        d["timing_summary"]=calc_timing(d["timing"],p,ref);csvout(o/"timing_summary.csv",d["timing_summary"])
    ctrl=[]
    if "protected_corners" in d:
        for v in LINES:
            a=[r for r in d["protected_corners"] if r["vin"]==v]
            crit=min(a,key=lambda r:r["fast_PM_deg"]);slow=min(a,key=lambda r:r["slow_PM_deg"]);z=max(a,key=lambda r:r["ratio_max"])
            ctrl.append(dict(line_V=v,sampled_cases=len(a),limiting_model=crit["name"],limiting_corner=int(crit["case_index"]),limiting_load_A=crit["load"],limiting_osc_Hz=crit["osc"],fast_min_phase_deg=crit["fast_PM_deg"],fast_min_gain_dB=min(r["fast_GM_dB"] for r in a),fast_worst_fc_Hz=crit["fc_Hz"],slow_min_phase_deg=slow["slow_PM_deg"],slow_worst_fc_Hz=slow["slow_fc_Hz"],worst_abs_Zout_over_Zin=z["ratio_max"],worst_ratio_Hz=z["ratio_at_Hz"],max_inner_pole=max(r["inner_rho"] for r in a)))
        # Cross-reference the exact row of the archived control/device table.
        from io import BytesIO, StringIO
        with zipfile.ZipFile(HOME/"source/reference_models.zip") as outer:
            member=next(n for n in outer.namelist() if n.endswith("/release_loop_sources.zip"))
            with zipfile.ZipFile(BytesIO(outer.read(member))) as inner:
                cc=list(csv.DictReader(StringIO(inner.read("sampled_corners.csv").decode())))
                table=next(n for n in inner.namelist() if n.endswith("loop_dcservo_fast_wide.csv"))
                plants=list(csv.DictReader(StringIO(inner.read(table).decode())))
        for q in ctrl:
            case=cc[q["limiting_corner"]];rp=plants[int(case["row"])]
            for k in ("lo","lm","cscale","esrscale","ctr","pole_Hz","ac_stack","gain_factor","lead_tolerance_sign"):q["controller_"+k]=rp[k]
            for k in ("width_offset_ns","pair_diode_drop_V","pair_dynamic_R_ohm","slope_A_usec"):q[k]=case[k]
            if q["limiting_model"]=="src6.8uH_30uF_lowdampCold_hi":
                q.update(cable_uH=1.0,cable_ohm=.015,guard_uH=1.725,input_choke_L_multiplier=1.2,bridge_bank_C_multiplier=.8,bridge_bank_ESR_multiplier=.5,film_C_multiplier=.9,film_intrinsic_ESR_ohm_per_branch=.005,film_damper_ohm_per_branch=.01485)
        csvout(o/"control_limits.csv",ctrl)
        from control_detail import export as export_control_detail
        export_control_detail(o,d,cc,plants)
    passive=o/"final_passive_emi_catch.json"
    if passive.exists():
        m=json.loads(passive.read_text())
        csvout(o/"passive_emissions_limits.csv",[dict(line_V=r["V"],at_Hz=r["frequency_Hz"],receiver_dBuV=r["peak_dBuV"],limit_dBuV=r["limit_dBuV"],remaining_dB=r["margin_dB"],extra_coherent_receiver_uVrms=10**(r["limit_dBuV"]/20)-10**(r["peak_dBuV"]/20),unmodeled_direct_J1_to_bus_pF=r["values"][-1]) for r in m])
    faults=[]
    if set(("final_edge_with_catch","sequence_ngspice","disconnect","reconnect"))<=d.keys():
        for v in LINES:
            edge=[r for r in d["final_edge_with_catch"]+d.get("winding_timestep",[]) if r["V"]==v]
            seq=[r for r in d["sequence_ngspice"] if r["line_V"]==v and r["sense"]=="PA"]
            normal=[r for r in seq if r["fault"]=="normal"];nom=next(r for r in normal if r["corner"]=="typ")
            broken=[r for r in seq if r["fault"]=="short"];unplug=[r for r in d["disconnect"] if r["line_V"]==v and r["catch"]!="none"]
            rec=next((r for r in d["reconnect"] if r["line_V"]==v),None)
            if rec is None or not edge or not normal or not unplug:continue
            faults.append(dict(line_V=v,limit_A=600/v,peak_all_edge_A=max(r["peak_A"] for r in edge),peak_100ns_A=max(r["peak_A"] for r in edge if r["edge_us"]==.1),max_block_V=max(r["Vds_V"] for r in edge),max_gate_V=max(r["Vgs_V"] for r in edge),max_connector_V=max(r["J1_peak_V"] for r in edge),cmd_ms=nom["first_cmd_ms"],ready_typ_ms=nom["first_ready_ms"],ready_slow_ms=max(r["first_ready_ms"] for r in normal),proof_open_mV=nom["open_proof_mV"],proof_closed_mV=nom["closed_proof_mV"],energy_RPRE_max_J=max(r["all_prestart_Rpre_J"] for r in normal),all_PA_states_expected=all(str(r["expected_state"]).lower()=="true" for r in seq),short_fault_bus_V=broken[0]["peak_bus_whole_trace_V"] if broken else "state-machine only",replug_reverse_QB1_V=rec["revqb"],disconnect_J1_min_V=min(r["jackmin"] for r in unplug),disconnect_J1_max_V=max(r["jackmax"] for r in unplug)))
        csvout(o/"precharge_limits.csv",faults)
    if "loss_probe" in d:
        baseline = {r["input_V"]: r for r in rows(HOME / "source/Layout_E_full_load_efficiency.csv")}
        primary = {r["line_V"]: r["iprimary_rms"] for r in d["loss_probe"]}
        windows = (
            ("power", "efficiency_estimate.csv", "700 to 800 us switched routed power-stage fixture"),
            ("regulated", "steady_efficiency_crosscheck.csv", "39 to 40 ms regulated replay"),
        )
        for group, filename, window in windows:
            estimates = []
            for measurement in d.get(group, []):
                line = measurement["line_V"]
                if line in primary:
                    estimates.append(loss_budget(measurement, primary[line], p, baseline[line], window))
            csvout(o / filename, estimates)
    from calibration import report
    report(o,p)
    from edge_figures import export as plot_edges
    plot_edges(o)
    plots(o)
    from headline import export
    export(o,p)
def loss_budget(r, primary_rms, p, reference, window):
    """Correct the common 60 W Layout E budget with routed RMS losses."""
    input_rms = r["iguard_rms"]
    relay_resistance = .031 * 10 / (10 + .031)
    old_bypass = input_rms ** 2 * relay_resistance
    driver_increase = 13 * (.029631 - .014)
    film_loss = sum(
        r[f"ifilm{i+1}_rms"] ** 2 * (.035 + trace_mohm * .001)
        for i, trace_mohm in enumerate(p["film_trace_mohm"])
    )
    winding = .001 * (input_rms ** 2 * p["guard_mohm"] + r["ifilter_rms"] ** 2 * p["filter_mohm"])
    primary_change = primary_rms ** 2 * p["bridge_delta"]["R_ohm"]
    core_vrms = r.get("eng_lcon_winding_vrms")
    core = core_vrms**2 / 1082 if core_vrms is not None else 0
    increase = r["ploss_bypass"] + winding + film_loss + core - old_bypass + driver_increase + primary_change
    return dict(
        line_V=r["line_V"], source_window=window,
        primary_current_window="700 to 800 us switched routed power-stage fixture",
        mean_output_current_A=r["mean_il"], Layout_E_loss_W=reference["updated_full_loss_estimate_W"],
        old_AQZ_parallel_10ohm_est_W=old_bypass, new_bypass_branch_W=r["ploss_bypass"],
        primary_diagonal_loss_delta_W=primary_change, primary_RMS_A=primary_rms,
        both_choke_hot_DC_copper_W=winding, estimated_vendor_Rp_loss_W=core,measured_LCON_winding_Vrms=core_vrms,all_dampers_film_ESR_and_routes_W=film_loss,
        new_J7_minus_old_allowance_W=driver_increase, net_input_increase_W=increase,
        Layout_E_eta_percent=reference["efficiency_estimate_pct"],
        Layout_FW_eta_percent=6000/(reference["estimated_total_input_W"]+increase),
        new_J7_allowance_A=.154,
    )

def plots(o):
    import matplotlib;matplotlib.use("Agg");import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size":9,"axes.spines.top":False,"axes.spines.right":False,"figure.dpi":125})
    if all((o/f"spectra/{name}.csv").exists() for v in LINES for name in (f"receiver_{v}_nominal",f"reference_{v}")):
        fig,axes=plt.subplots(1,3,figsize=(11.1,3.8),sharey=True)
        def peaks(f,y):
            ix=np.flatnonzero((f>=150000)&(f<=30e6))
            pair=np.rint(f[ix]/np.median(np.diff(f))).astype(int)//2
            pk=np.array([group[np.argmax(y[group])] for b in np.unique(pair) if len(group:=ix[pair==b])])
            bins=np.floor(np.log10(f[pk])*32)
            return [group[np.argmax(y[group])] for b in np.unique(bins) if len(group:=pk[bins==b])]
        for ax,v in zip(axes,LINES):
            for file,name,color in [(o/f"spectra/reference_{v}.csv","Layout E","#606B75"),(HOME/f"source/Layout_F_receiver_{v}.csv","Layout F","#bd8f42"),(o/f"spectra/receiver_{v}_nominal.csv","Layout FW","#007178")]:
                xx=rows(file);x=np.array([r["frequency_Hz"] for r in xx]);y=np.array([r["one_port_dBuV"] for r in xx]);good=(x>=.15e6)&(x<=30e6)
                # Retain the highest harmonic in each close logarithmic packet.
                pk=peaks(x,y)
                ax.semilogx(x[pk]/1e6,y[pk],marker=".",ms=2,lw=1.15,label=name,color=color)
            passive=o/f"passive_spectrum_{v}.csv"
            if passive.exists():
                q=rows(passive);f=np.array([r["frequency_Hz"] for r in q]);z=np.array([r["one_port_dBuV"] for r in q])
                pk=peaks(f,z)
                ax.semilogx(f[pk]/1e6,z[pk],lw=1,ls="--",color="#6061A0",label="FW limiting component corner")
            ax.semilogx(x[good]/1e6,[r["one_port_dBuV"]+r["margin_dB"] for r,g in zip(xx,good) if g],color="#9E492C",label="Average comparison limit",ls="--")
            ax.set(title=f"{v} V, 5 A",xlabel="Frequency (MHz)",xlim=(.15,30),ylim=(-40,100));ax.grid(alpha=.22);ax.set_xticks([.2,1,5,30],["0.2","1","5","30"])
        axes[0].set_ylabel("Single LISN port (dBµV RMS)");fig.legend(*axes[0].get_legend_handles_labels(),loc="lower center",ncol=3,frameon=False)
        fig.text(.5,.18,"Layout FW · c641c32b · largest line per adjacent harmonic pair on one terminated port.",ha="center",fontsize=8);fig.tight_layout(rect=(0,.21,1,1));fig.savefig(o/"conducted_noise.png",dpi=180);plt.close(fig)
    traces=[o/f"precharge_waveforms/{v}_typ_normal_PA.csv" for v in LINES]
    if all(t.exists() for t in traces) and (o/"sequence_ngspice.csv").exists():
        seq=rows(o/"sequence_ngspice.csv")
        fig,ax=plt.subplots(2,1,figsize=(8,4.7),sharex=True)
        for v,path,color in zip(LINES,traces,("#007178","#4F648F","#B46531")):
            points=np.genfromtxt(path,delimiter=",",names=True)
            data=next(r for r in seq if r["line_V"]==v and r["corner"]=="typ" and r["fault"]=="normal" and r["sense"]=="PA")
            ts=points["t_s"]*1000
            ax[0].plot(ts,points["Vbus_V"],color=color,lw=1.1,label=f"{v} V")
            ax[1].plot(ts,1000*points["delta_PA_V"],color=color,lw=1.1)
            for x,shape in [(data["first_cmd_ms"],"o"),(data["first_ready_ms"],"s")]:
                ax[0].scatter(x,np.interp(x,ts,points["Vbus_V"]),color=color,s=23,marker=shape,zorder=3)
        ax[0].set_ylabel("Bridge input (V)");ax[0].legend(frameon=False,ncol=3,loc="lower right");ax[1].set(xlabel="Time after input power is applied (ms)",ylabel="RAW minus PA (mV)",ylim=(-5,685),xlim=(0,110));ax[0].set_title("Layout FW · c641c32b · discharged converter, normal firmware sequence")
        from matplotlib.lines import Line2D
        voltage_legend=ax[0].get_legend();ax[0].add_artist(voltage_legend)
        sig=[Line2D([],[],color=".25",marker=q,ls="none",label=t) for q,t in (("o","Bypass command"),("s","PWM ready"))]
        ax[0].legend(handles=sig,frameon=False,ncol=2,loc="center right",fontsize=8)
        for line in ax:line.grid(alpha=.22)
        fig.tight_layout();fig.savefig(o/"precharge_sequence.png",dpi=180);plt.close(fig)
    if (o/"protected_spice_bode.csv").exists():
        a=rows(o/"protected_spice_bode.csv");fig,axes=plt.subplots(2,2,figsize=(9,5.1),sharex=True)
        for v,c in zip(LINES,("#007178","#4F648F","#B46531")):
            for fam,ls in [("nominal","-"),("minimum","--")]:
                g=[r for r in a if r["vin"]==v and r["family"]==fam]
                if not g:continue
                for j,loop in enumerate(["fast","slow"]):
                    f=[r["f_Hz"] for r in g];phase=np.rad2deg(np.unwrap(np.deg2rad([r[loop+"_phase_deg"] for r in g])))
                    if phase[0]>0:phase-=360
                    axes[0,j].semilogx(f,[r[loop+"_dB"] for r in g],ls,color=c,lw=.9,label=f"{v} V "+("nominal" if fam=="nominal" else "adverse"))
                    axes[1,j].semilogx(f,phase,ls,color=c,lw=.9)
        for j,title in enumerate(["Type II return ratio","Precision return ratio, Type II closed"]):
            axes[0,j].set_title(title);axes[0,j].axhline(0,color=".6",lw=.7);axes[1,j].axhline(-135,color=".6",lw=.7,ls=":");axes[1,j].set_xlabel("Frequency (Hz)")
        axes[0,0].set_ylabel("Gain (dB)");axes[1,0].set_ylabel("Phase (degrees)")
        for ax in axes.flat:ax.grid(alpha=.2)
        fig.legend(*axes[0,0].get_legend_handles_labels(),loc="lower center",ncol=3,frameon=False);fig.text(.5,.115,"Layout FW · c641c32b · adverse control cases use 1.5 A load and a 196 kHz clock.",ha="center",fontsize=8);fig.tight_layout(rect=(0,.17,1,1));fig.savefig(o/"loop_injection.png",dpi=180);plt.close(fig)
if __name__=="__main__":main()

