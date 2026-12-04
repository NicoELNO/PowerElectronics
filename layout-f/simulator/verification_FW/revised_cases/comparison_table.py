"""Compare design releases using measured files, with explicit pass limits and provenance."""
import argparse
import csv
import json
from pathlib import Path

from build_cases import ROOT, digest
from run import csvout
from warm_equivalence import verify_result


def read(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ("board","params","work","cad","control","out"):
        p.add_argument("--"+opt,type=Path,required=True)
    p.add_argument("--injection-dir",type=Path)
    a=p.parse_args()
    tests=a.work/"tests";ev=a.work/"evidence"
    route=json.loads(a.params.read_text(encoding="utf-8-sig"))
    board=digest(a.board)
    if route["board_sha256"]!=board:raise ValueError("Board does not match extraction")
    f0=json.loads((ROOT/"simulation_FW/source/Layout_F_headline_reference.json").read_text())["results_by_line"]
    first={int(r["J1_V"]):r for r in f0}
    old={int(r["line_V"]):r for r in read(ROOT/"reference/E_line_results.csv")}
    efficiencies={int(r["input_V"]):r for r in read(ROOT/"simulation_FW/source/Layout_E_full_load_efficiency.csv")}
    rows=[];missing=[]
    def add(test,rev,limit,margin,condition,evidence,e="—",f="—",state="Reported"):
        rows.append(dict(Measurement=test,**{"Layout E":e,"First routed F":f,"Revised F":rev,"Limit":limit,
            "Remaining margin":margin,"Operating condition":condition,"Disposition":state,"Evidence":evidence}))
    def check(test,value,unit,limit,direction,condition,evidence,e="—",f="—",digits=3):
        gap=(limit-value) if direction in ("≤","<") else (value-limit)
        passed=gap>=0 if direction in ("≤","≥") else gap>0
        add(test,f"{value:.{digits}f} {unit}",f"{direction}{limit:g} {unit}",f"{gap:+.{digits}f} {unit}",
            condition,evidence,e,f,"Pass" if passed else "Fail")
    def available(path,topic):
        if path.is_file():return True
        missing.append(topic);return False
    r=route
    coil=r["guard_component"]
    add("Connector choke",f"{coil['mpn']}, {coil['L_nominal_uH']:.2f} µH ±{coil['L_tolerance_pct']:g}%",
        f"{coil['working_voltage_V']} V working voltage","",f"LCON1, typical self-resonance {coil['SRF_typ_MHz']:.2f} MHz",
        "extraction/routed.json")
    add("Connector choke winding DCR",f"{coil['R_winding_125C_mohm']:.4f} mΩ at 125 °C","Hot tolerance corner","",
        f"From a maximum winding resistance of {coil['R_winding_max_20C_mohm']:.3f} mΩ at 20 °C",
        "extraction/routed.json")
    add("PCB outline", "185.5 × 124.5 mm", "Mechanical comparison", "+31.1% area vs E",
        "Four copper layers, 250 V choke and two heatsinks", "Views/Annotated_layout.pdf",
        "141.5 × 124.5 mm", "185.5 × 124.5 mm")
    check("Hot operating bypass resistance",r["bypass_mohm"],"mΩ",15,"<","Copper at 125 °C, both channels hot",
          "extraction/routed.json","50 mΩ max at 25 °C","7.03 mΩ")
    for name,key in (("Connector loop","connector_loop_nh"),("Catch-diode loop","catch_loop_nh"),("Common film-capacitor return","common_return_nh")):
        add(name,f"{r[key]:.4f} nH","Extracted","","Physical winding lands and routed returns","extraction/routed.json")
    for i,(l,esl) in enumerate(zip(r["film_loop_nh"],r["film_component_esl_nh"]),1):
        add(f"Film branch {i}, PCB / with package",f"{l:.3f} / {l+esl:.3f} nH","Extracted","",
            "PCB diagonal including return. Mutuals are in the full matrix.","extraction/routed.json")
    drc=json.loads((a.cad/"DRC.json").read_text());erc=json.loads((a.cad/"ERC.json").read_text())
    copper=json.loads((a.cad/"Copper_and_assembly_audit.json").read_text())
    if copper["pcb_sha256"]!=board:raise ValueError("CAD checks are from a different board")
    for label,count in (("KiCad ERC",sum(len(s["violations"]) for s in erc["sheets"])),("KiCad DRC",len(drc["violations"])),
                        ("Unconnected copper",len(drc["unconnected_items"])),("Schematic parity",len(drc["schematic_parity"]))):
        check(label,count,"findings",0,"≤",f"{copper['verified_electrical_lands']} named pads matched","CAD_verification",digits=0)
    timing=ev/"timing/vendor_timing.csv"
    if available(timing,"40 V guarded timing"):
        row=read(timing)[0]
        for label,key,e,f in (("40 V guarded pulse reserve","guarded_ns","20.58 ns","15.46 ns"),
                              ("2.5 A input sensitivity","guarded_2p5A_ns","—","13.11 ns")):
            cond="40.00 V source, 5 A output, 204 kHz, 200 ns gap"
            if key=="guarded_ns":
                cond+=f". Pre-routing prediction 14.46 ns, {100*float(row[key])/14.46:.2f}% retained"
            else:
                cond+=". Assumed input path current 2.50 A"
            check(label,float(row[key]),"ns",0,">",cond,
                  "results/timing/vendor_timing.csv",e,f)
        for title,key in (("Choke and connector access drop","hot_LGUARD_drop_mV"),("Bypass MOSFETs and RPRE parallel drop","hot_pair_parallel_RPRE_drop_mV"),
                         ("QB1 drop","QB1_drop_mV"),("Filter plus PCB drop","hot_LFIL_drop_mV")):
            add(title,f"{float(row[key]):.3f} mV","Input path","","40 V full load; "+f"{float(row['source_A']):.4f} A average input",
                "results/timing/vendor_timing.csv")
    plug=ev/"plug/vendor_summary.json"
    if available(plug,"Choke voltage and connector current"):
        data=json.loads(plug.read_text())
        if data["board_sha256"]!=board:raise ValueError("Wrong cold plug board")
        for v in (40,50,60):
            col=data["lines"][str(v)]
            current=col["J1_peak_A"];voltage=col["winding_max_V"];neg=col["winding_min_V"]
            detail=lambda q:f"{v} V, cable {q['cable_nH']} nH, edge {q['source_edge_us']} µs, winding {q['winding_uH']} µH"
            check("Cold plug J1 peak",current["J1_peak_A"],"A",600/v,"≤",detail(current),"results/plug/vendor_summary.json",f=f"{first[v]['coldplug_all_edges_peak_A']:.3f} A")
            check("Positive choke voltage",voltage["winding_max_V"],"V",250,"≤",detail(voltage),"results/plug/vendor_summary.json")
            check("Negative choke voltage",neg["winding_min_V"],"V",-250,"≥",detail(neg),"results/plug/vendor_summary.json")
    grid=ev/"plug/vendor_grid.csv"
    if available(grid,"Cold-plug bypass VDS/VGS"):
        for v in (40,50,60):
            batch=[q for q in read(grid) if int(q["J1_line_V"])==v]
            for idx in (1,2):
                for meas,rating in (("VDS",100),("VGS",20)):
                    key=f"{meas}{idx}_V";rr=max(batch,key=lambda q:float(q[key]))
                    check(f"QBP{idx} positive {meas} at plug-in",float(rr[key]),"V",rating,"<",
                        f"{v} V, cable {rr['cable_nH']} nH, edge {rr['source_edge_us']} µs, winding {rr['winding_uH']} µH",
                        "results/plug/vendor_grid.csv")
    for v in (40,50,60):
        cond=f"{v} V, 5 A";f=first[v];e=old[v]
        reg=tests/f"regulation/{v}/result.csv"
        if available(reg,f"{v} V continuous regulation and load"):
            rr=read(reg)[0];verify_result(reg.parent,rr,board)
            src=f"results/regulation/{v}/result.csv"
            add("J2 mean, full-load 40 ms",f"{float(rr['mean_j2']):.5f} V","12.00 V setpoint","",cond,src,f=f"{f['J2_V']:.5f} V")
            if v==50:
                check("Absolute J2 trim error in the 40 ms switched run",abs(float(rr["mean_j2"])-12)*1000,
                    "mV",2,"≤",cond+", frozen RP1; report §5.7.3 trim window",src,digits=3)
            for label,lim in (("J2 ripple, PS 6 specification",250),("J2 ripple, group design target",120)):
                check(label,1000*float(rr["ripple_j2"]),"mV",lim,"<",cond,src,e["normal_ripple_mV"],f"{f['ripple_mVpp']:.3f} mV")
            add("Bridge bus, full-load mean",f"{float(rr['mean_bus']):.4f} V","Report","",cond,src,f=f"{f['full_load_bus_V']:.4f} V")
            add("J2 before nominal load removal",f"{float(rr['before']):.5f} V","Report","",cond,src)
            check("Nominal load removal rise",float(rr["rise_mV"]),"mV",360,"≤",cond,src)
            check("Nominal load removal peak",float(rr["absolute_peak_V"]),"V",12.360,"≤",cond,src,digits=4)
            warm_latch=max(float(rr[k]) for k in ("settled_latch_max","open_latch_max","return_latch_max"))
            check("Nominal protection latch during regulation, removal and return",warm_latch,"V",2.5,"<",cond,src)
            add("Nominal load return minimum",f"{float(rr['return_j2_min']):.4f} V","Report","",cond,src)
            observed=rr.get("return_evidence_method")=="observed_return_only"
            end_note=(f"Sustained settling unconfirmed through {float(rr['restored_observation_ms']):.3f} ms"
                      if observed else "Beyond observation")
            add("Nominal 1% recovery after 5 A return",rr["recovered_ms"]+" ms" if rr["recovered_ms"] else end_note,
                "Enter 11.88–12.12 V and remain there","",cond,src,state="Reported" if rr["recovered_ms"] else "Open")
        upper=tests/f"upper-load/{v}/result.csv"
        if available(upper,f"{v} V upper-reference load removal"):
            rr=read(upper)[0];src=f"results/upper-load/{v}/result.csv";when=cond+", weak optical sample and upper-reference tolerances"
            verify_result(upper.parent,rr,board)
            add("J2 before upper-reference load removal",f"{float(rr['before']):.4f} V","Report","",when,src,e["pre_removal_V"],f["load_step_before_V"])
            check("Upper-reference load removal rise",float(rr["rise_mV"]),"mV",360,"≤",when,src,e["rise_mV"],f"{f['load_release_rise_V']*1000:.2f} mV")
            check("Upper-reference load removal peak",float(rr["peak"]),"V",12.360,"≤",when,src,e["absolute_J2_peak_V"],f["load_release_absolute_peak_V"],4)
            check("Upper-reference removal/return latch",float(rr["latch"]),"V",2.5,"<",when,src,f=f["return_fault_V"])
            add("Upper-reference pre-release drift and DC offset",
                f"{float(rr['drift_mV']):+.3f} mV drift, {float(rr['actual_minus_DC_mV']):+.3f} mV from DC",
                "Report initial condition","",when,src)
            add("Upper-reference 5 A return minimum",f"{float(rr['minimum_return']):.4f} V","Report","",when,src,f=f["return_minimum_V"])
            add("Upper-reference 1% return recovery",rr["return_recovery_ms"]+" ms" if rr["return_recovery_ms"] else "Beyond observation",
                "Enter 11.88–12.12 V and remain there","",when,src)
        protection=tests/f"protection/overload/{v}/result.csv"
        if available(protection,f"{v} V 1.20 Ω overload"):
            rr=read(protection)[0]
            verify_result(protection.parent,rr,board)
            check("Largest choke current before protection latched",float(rr["peak_before_latch"]),"A",8.5,"<",
                  f"{v} V, 1.20 Ω overload after preconditioning",f"results/protection/overload/{v}/result.csv",e["choke_overload_peak_A"],f["overload_choke_peak_A"])
            check("Largest choke current through gate inhibition",float(rr["peak_before_block"]),"A",8.5,"<",
                  f"{v} V, 1.20 Ω overload, includes latch and gate propagation delays",f"results/protection/overload/{v}/result.csv")
            add("Instantaneous choke current at overload latch",f"{float(rr['choke_at_latch']):.4f} A",
                "Report separately from earlier peak","",f"{v} V, 1.20 Ω overload",f"results/protection/overload/{v}/result.csv")
    startup=ev/"startup/startup_summary.csv"
    if available(startup,"Post-READY startup"):
        for rr in read(startup):
            chk=f"{rr['input_V']} V, discharged J2, {rr['soft_start']} soft start, 2.4 Ω"
            add("Startup J2 peak",f"{float(rr['J2_peak_V']):.4f} V","Record cold-start excursion","",chk,
                "results/startup/startup_summary.csv")
            add("First crossing of 90% J2",f"{float(rr['ninety_percent_ms']):.2f} ms","Report","",chk,
                "results/startup/startup_summary.csv")
    win=ev/"startup/native_startup_windows.csv"
    if available(win,"Switched startup protection windows"):
        for v in (40,50,60):
            ww=[r for r in read(win) if int(r["input_V"])==v]
            if len(ww)!=4:raise ValueError("Missing native aperture")
            worst=min(ww,key=lambda x:float(x["trip_margin_mV"]))
            cond=f"{v} V, {worst['soft_start']} soft start, {worst['aperture']} window (scored after initial 100 µs)"
            check("Startup comparator reserve",float(worst["trip_margin_mV"]),"mV",0,">",cond,"results/startup/native_startup_windows.csv",
                f=f"{first[v]['startup_switched_window_min_margin_mV']:.3f} mV (first F sampled windows)")
            if all(x.get("complete_aperture_margin_mV") for x in ww):
                whole=min(ww,key=lambda x:float(x["complete_aperture_margin_mV"]))
                check("Startup comparator reserve over complete switched aperture",float(whole["complete_aperture_margin_mV"]),"mV",0,">",
                    f"{v} V, {whole['soft_start']} soft start, {whole['aperture']} window, includes initial switching cycles",
                    "results/startup/native_startup_windows.csv")
            check("Startup latch, largest in four windows",max(float(x["latch_max_V"]) for x in ww),"V",2.5,"<",f"{v} V, all four switched windows","results/startup/native_startup_windows.csv",
                f=f"{first[v]['startup_latch_peak_V']:.3f} V")
    population=a.work/"population.json"
    revised_start=population.is_file() and "startup_population" in json.loads(population.read_text())
    if revised_start:
        high=ev/"startup-high-NR/high_NR_startup.csv"
        if available(high,"33 µF effective secondary reference startup at six line/charging corners"):
            batch=read(high)
            if len(batch)!=6 or any(q["board_sha256"]!=board for q in batch):raise ValueError("Incomplete upper-CP3 corner sweep")
            for v in (40,50,60):
                group=[q for q in batch if int(q["input_V"])==v]
                worst=min(group,key=lambda q:float(q["margin_to_885mV_mV"]))
                check("Upper CP3 effective value, startup comparator reserve",float(worst["margin_to_885mV_mV"]),"mV",0,">",
                    f"{v} V, 33 µF effective, {worst['soft_start']} soft start, 95 µs switched window","results/startup-high-NR/high_NR_startup.csv")
                check("Upper CP3 effective value, startup latched cases",sum(q["latched"].lower()=="true" for q in group),"cases",0,"≤",
                    f"{v} V, 33 µF effective, both charging corners","results/startup-high-NR/high_NR_startup.csv",digits=0)
        history=ev/"startup-high-NR/limiting_history.json"
        if available(history,"33 µF effective reference, switched startup with prehistory"):
            proof=json.loads(history.read_text())
            q=proof["worst_initial_window"];m=proof["metrics"]
            check("Upper CP3 limiting point, sustained switched startup latch",float(m["event_fault"]),"V",2.5,"<",
                f"{q['input_V']} V, {q['soft_start']} charging, 200 µs switched prehistory and 800 µs observation",
                "results/startup-high-NR/limiting_history.json")
        delay=ev/"startup-delay/delay_and_charge.csv"
        if available(delay,"Secondary delay tolerance and retained charge"):
            batch=read(delay)
            if len(batch)!=18 or any(q["PCB"]!=board for q in batch):raise ValueError("Incomplete UV holdoff test")
            for v in (40,50,60):
                worst=max((q for q in batch if int(q["input_V"])==v),key=lambda q:float(q["J2_max_V"]))
                add("Upper J2 voltage with tolerance and retained secondary charge",f"{float(worst['J2_max_V']):.4f} V",
                    "Record cold-start excursion","",f"{v} V, {worst['startup']} soft start, {worst['case']}, τ = {worst['R_times_C_ms']} ms",
                    "results/startup-delay/delay_and_charge.csv")
    ready=ev/"system/ready_before_pwm.csv"
    if available(ready,"BUS_READY interlock"):
        cases=read(ready)
        for v in (40,50,60):
            rr=[x for x in cases if int(x["line_V"])==v and x["fault"]=="normal"]
            x=min(rr,key=lambda y:float(y["margin_after_READY_ms"]))
            chk=f"{v} V, {x['MCU_corner']} MCU, {x['SS_corner']} soft start"
            check("First PWM after BUS_READY",float(x["margin_after_READY_ms"]),"ms",0,">",chk,"results/system/ready_before_pwm.csv")
            faults=[x for x in cases if int(x["line_V"])==v and x["fault"] in ("open","short")]
            if {r["fault"] for r in faults}!={"open","short"}:raise ValueError("Missing stuck-bypass corner")
            check("Stuck-open / short PWM inhibition",max(float(r["whole_run_PWM_peak_V"]) for r in faults),"V",2.5,"<",
                  f"{v} V, independent of physical fault current","results/system/ready_before_pwm.csv")
    firmware=ev/"system/firmware_cases.csv"
    if available(firmware,"Independent connector power-up orders"):
        for mode,order in ((2,"J7 first, J1 arrives at 40 ms"),(3,"J1 first, J7 arrives at 40 ms")):
            for v in (40,50,60):
                cases=[rr for rr in read(firmware) if int(rr["line_V"])==v and int(rr["mode"])==mode]
                failures=sum(rr["pass"]!="1" or rr["final_ready"]!="1" for rr in cases)
                if not cases:raise ValueError("Missing power-up order")
                check("Precharge qualification in either connector order",failures,"failures",0,"≤",
                    f"{v} V, {order}, {len(cases)} firmware and analog-plant variations","results/system/firmware_cases.csv",digits=0)
    seq=ev/"system/sequence_ngspice.csv"
    if available(seq,"Stuck-open current independent of inhibits"):
        for v in (40,50,60):
            ff=[rr for rr in read(seq) if int(rr["line_V"])==v and rr["fault"]=="open"]
            hi=max(float(rr["LF_model_max_source_A"]) for rr in ff)
            add("Stuck-open J1 fault current, precharge time scale",f"{hi:.3f} A","Report separately from firmware lockout","",
                f"{v} V, open bypass, low-frequency charging model","results/system/sequence_ngspice.csv")
    bounce=ev/"system/disconnect.csv"
    if available(bounce,"Disconnect and bounce with fitted ES3D"):
        for v in (40,50,60):
            cases=[rr for rr in read(bounce) if int(rr["line_V"])==v and rr["catch"]!="none"]
            for key,sign,op,limit in (("coilmin","negative","≥",-250),("coilmax","positive","≤",250)):
                rr=(min if key=="coilmin" else max)(cases,key=lambda q:float(q[key]))
                check("Disconnect/bounce "+sign+" choke voltage",float(rr[key]),"V",limit,op,
                    f"{v} V, {rr['Cterminal_pF']} pF terminal, contact opens in {rr['contact_open_ns']} ns, interrupt {rr['interrupt_us']} µs",
                    "results/system/disconnect.csv")
    welded=ev/"system/welded_bypass_current.csv"
    if available(welded,"Welded bypass fault current"):
        for v in (40,50,60):
            rr=max((r for r in read(welded) if int(float(r["line_V"]))==v),key=lambda q:float(q["connector_peak_A"]))
            add("Stuck-short J1 fault current",f"{float(rr['connector_peak_A']):.3f} A","Fault current, reported separately","",
                f"{v} V, {rr['source_rise_ns']} ns source, {rr['cable_nH']} nH cable","results/system/welded_bypass_current.csv")
    j7=ev/"system/j7_practical_source.csv"
    if available(j7,"J7 current envelope"):
        rr=max(read(j7),key=lambda q:float(q["connector_peak_mA"]))
        check("Normal J7 connector current",float(rr["connector_peak_mA"]),"mA",200,"≤",
              f"{rr['rail_setting_V']} V supply, {rr['source_limit_mA']} mA limit, initially discharged external capacitance",
              "results/system/j7_practical_source.csv")
    j7fault=ev/"system/j7_auxiliary_hotplug.csv"
    if available(j7fault,"Auxiliary hard-contact comparison"):
        rr=max(read(j7fault),key=lambda q:float(q["connector_peak_A"]))
        add("J7 high-energy hot-plug comparison",f"{float(rr['connector_peak_A']):.3f} A","External source comparison","",
            rr["case"],"results/system/j7_auxiliary_hotplug.csv")
    recl=ev/"system/reconnect.csv"
    if available(recl,"Charged bus replug"):
        for rr in read(recl):
            add("Charged replug peak / reverse current",f"{float(rr['peak']):.3f} / {float(rr['minsrc']):.3f} A",
                "Report separately from cold plug","",f"60 V charged bus reconnect to {rr['line_V']} V J1","results/system/reconnect.csv")
    rplug=ev/"plug/historical_pulse_widths.csv"
    if available(rplug,"Different 104.71 V and 9.01 A replay conditions"):
        for rr in read(rplug):
            prior="104.71 V / 7.23 A" if "winding" in rr["case"] else "9.01 A at J1"
            add("Historical cold-plug replay",f"{float(rr['peak_V']):.2f} V, {float(rr['current_peak_A']):.3f} A, FWHM {float(rr['positive_pulse_FWHM_ns']):.2f} ns",
                "250 V / 10 A",f"{float(rr['headroom_to_250_V']):.2f} V",rr["case"]+"; 0.12 ns maximum timestep",
                "results/plug/historical_pulse_widths.csv",f=prior)
    energy=ev/"system/precharge_energy_vs_curve.csv"
    if available(energy,"RPRE pulse energy"):
        for rr in read(energy):
            v=int(rr["input_V"])
            check("RPRE1 energy",float(rr["native_total_prestart_J"]),"J",float(rr["minimum_curve_J"]),"<",
                f"{v} V, {rr['source_corner']}, Vishay single-pulse curve","results/system/precharge_energy_vs_curve.csv",f=first[v]["RPRE_max_J"])
    line=ev/"line/line_result.json"
    if available(line,"40→60→40 V line step"):
        rr=json.loads(line.read_text());cond="J1 100 µs up, 2.9 ms hold, 100 µs down, J2 5 A"
        for name,signal in (("Bridge bus excursion","bus"),("J2 excursion","j2")):
            add(name,f"{rr['event_'+signal+'_min']:.4f} to {rr['event_'+signal+'_max']:.4f} V","Report","",cond,"results/line/line_result.json")
        check("Maximum line-step bus voltage at C1/C5/C6",rr["event_bus_max"],"V",100,"<",cond,"results/line/line_result.json")
        if rr["recovery_to_12V_1pct_after_downramp_ms"] is not None:
            add("J2 recovery after the 60 to 40 V ramp",f"{rr['recovery_to_12V_1pct_after_downramp_ms']:.3f} ms",
                "Enter 11.88–12.12 V and remain there","",cond,"results/line/line_result.json")
        check("Line transient latch",rr["event_fault_max"],"V",2.5,"<",cond,"results/line/line_result.json")
    bounds=a.control/"fully_crossed_phase_bounds.csv"
    if available(bounds,"Full sampled fast-loop margin"):
        for rr in read(bounds):
            v=int(rr["input_V"]);lower=rr["endpoint"]=="min"
            check("Fast Type II "+("minimum" if lower else "maximum")+" phase margin",float(rr["PM_deg"]),"°",45 if lower else 75,
                  "≥" if lower else "≤",f"{v} V, {rr['load_A']} A, {rr['oscillator_Hz']} Hz oscillator, {rr['optical_curve']}",
                  "results/control/fully_crossed_phase_bounds.csv",old[v]["fast_PM_min_deg"] if lower else "—",
                  first[v]["TypeII_worst_phase_deg"] if lower else "—")
    nominal=a.control/"nominal/native_loops_and_bias.csv"
    endpoints=a.control/"direct_extremes.csv"
    if available(endpoints,"Independent RF4/RF5 native endpoint checks"):
        ee=read(endpoints)
        for v in (40,50,60):
            batch=[q for q in ee if int(q["input_V"])==v]
            for key,extreme,lim,op in (("fast_min_deg",min,45,"≥"),("fast_max_deg",max,75,"≤")):
                rr=extreme(batch,key=lambda q:float(q[key]))
                check("Native fast phase, independent collector resistors",float(rr[key]),"°",lim,op,
                    f"{v} V, {rr['load_A']} A, {rr['oscillator_Hz']} Hz; RF4 ×{rr['RF4_ratio']}, RF5 ×{rr['RF5_ratio']}",
                    "results/control/direct_extremes.csv")
    catalog=a.control/"catalog_full/catalog_phase_bounds.csv"
    if available(catalog,"Catalog tolerance, leakage and temperature phase sweep"):
        for rr in read(catalog):
            low=rr["endpoint"]=="min"
            check("Purchasing population "+("minimum" if low else "maximum")+" fast-loop phase margin",
                float(rr["PM_deg"]),"°",45 if low else 75,"≥" if low else "≤",
                f"{rr['input_V']} V, crossover {float(rr['crossover_Hz']):.1f} Hz, CF3 leakage {rr['CF3_leak_uA']} µA",
                "results/control/catalog_full/catalog_phase_bounds.csv")
    catalog_native=a.control/"catalog_full/native_catalog_bounds.csv"
    if available(catalog_native,"Independent native check at the six purchasing-population extrema"):
        for rr in read(catalog_native):
            low=rr["endpoint"]=="min"
            check("Native purchasing endpoint, "+("lower" if low else "upper")+" phase margin",
                float(rr["native_PM_deg"]),"°",45 if low else 75,"≥" if low else "≤",
                f"{rr['input_V']} V, {rr['load_A']} A, {rr['oscillator_Hz']} Hz oscillator, {rr['reference']} shunt, {float(rr['native_crossover_Hz']):.1f} Hz crossover",
                "results/control/catalog_full/native_catalog_bounds.csv")
    if available(nominal,"Native nominal control and bias"):
        for rr in read(nominal):
            if rr["family"]!="nominal" or rr["optical_specimen"]!="Fixed device, 25 C":continue
            v=int(rr["input_V"]);pfast=float(rr["fast_PM_deg"])
            add("Nominal fast crossover / phase margin",f"{float(rr['fast_crossover_Hz']):.1f} Hz / {pfast:.2f}°",
                "45–75°, aim near 70°",f"{min(75-pfast,pfast-45):.2f}°",f"{v} V, 5 A, physical room optical sample",
                "results/control/nominal/native_loops_and_bias.csv",f"{ {40:1689,50:1717,60:1735}[v]} Hz",
                f"{first[v]['nominal_TypeII_crossover_Hz']:.0f} Hz",state="Pass" if 45<=pfast<=75 else "Fail")
            add("Slow precision crossover / phase margin",f"{float(rr['slow_crossover_Hz']):.3f} Hz / {float(rr['slow_PM_deg']):.2f}°",
                "Report with fast loop closed","",f"{v} V, 5 A","results/control/nominal/native_loops_and_bias.csv")
            if v==50:
                crossover=float(rr["fast_crossover_Hz"])
                add("Fast-loop bandwidth relative to the original design target",f"{crossover:.1f} Hz",
                    "Original 6000 Hz target",f"{crossover-6000:+.1f} Hz",
                    "50 V, 5 A, room temperature. Final report's Layout E design aimed for approximately 1750 Hz.",
                    "results/control/warm_equivalence/Report_feedback_note.md",e="1717 Hz",
                    f=f"{first[v]['nominal_TypeII_crossover_Hz']:.0f} Hz",state="Historical target")
    receiver=ev/"receiver/receiver_summary.csv"
    if available(receiver,"Terminated differential-mode LISN, three lines and limiting corners"):
        for rr in read(receiver):
            v=int(rr["input_V"]);case=rr["case"];f=first[v];cond=f"{v} V, 5 A, {case}, clock {rr['clock_Hz']} Hz"
            check("Smallest terminated-port harmonic margin",float(rr["band_min_margin_dB"]),"dB",0,"≥",cond+f", {float(rr['worst_Hz'])/1e6:.4f} MHz",
                "results/receiver/receiver_summary.csv",f=f["coupled_worst_margin_dB"] if case=="limiting_receiver" else f["nominal_F_receiver_margin_dB"])
            check("All-bin Fourier margin",float(rr["all_bin_minimum_margin_dB"]),"dB",0,"≥",cond+f", {float(rr['all_bin_limiting_frequency_Hz'])/1e6:.4f} MHz",
                "results/receiver/receiver_summary.csv")
            if case=="receiver":
                add("200 kHz, one terminated port",f"{float(rr['tone_dBuV']):.3f} dBµV","53.61 dBµV average curve",
                    f"{53.6106-float(rr['tone_dBuV']):.3f} dB",cond,"results/receiver/receiver_summary.csv",
                    f"{f['E_nominal_200k_dBuV']:.3f} dBµV",f"{f['F_nominal_200k_dBuV']:.3f} dBµV")
    imped=ev/"impedance/three_impedance_limits.csv"
    if available(imped,"Middlebrook port checks"):
        for rr in read(imped):
            check("Middlebrook separation, "+rr["condition"],float(rr["minimum_separation_dB"]),"dB",0,">",
                  f"{rr['line_V']} V, {rr['load_A']} A, {float(rr['frequency_Hz'])/1000:.3f} kHz","results/impedance/three_impedance_limits.csv")
    closed=a.control/"closed_input/closed_input_bounds.csv"
    if available(closed,"Finite closed-loop converter input impedance"):
        for rr in read(closed):
            check("Filter output to closed-loop converter input impedance",float(rr["gap_dB"]),"dB",0,">",
                  f"{rr['input_V']} V, {rr['load_A']} A, {float(rr['frequency_Hz'])/1000:.3f} kHz, {rr['source_filter']}",
                  "results/control/closed_input/closed_input_bounds.csv")
    signed=(a.injection_dir or tests/"injection")/"result.json"
    if available(signed,"Signed switched loop injection"):
        inj=json.loads(signed.read_text())
        if inj["board_sha256"]!=board:raise ValueError("Switched injection board mismatch")
        pm=inj["phase_margin_deg"]
        add("Signed switched fast-loop phase margin",f"{pm:.3f}°","45–75°",f"{min(75-pm,pm-45):.3f}°",
            "50 V, 5 A, two signed injections, room sample with 16 kHz optical pole",
            "results/injection/result.json",state="Pass" if 45<=pm<=75 else "Fail")
    matched=ev/"matched-recovery/matched_recovery.csv"
    if available(matched,"Matched compensation settling comparison"):
        for rr in read(matched):
            add("Settling time vs original compensation",f"{float(rr['routed_revision_recovery_ms']):.3f} ms",
                "Prefer faster recovery",f"{float(rr['revision_minus_released_recovery_ms']):+.3f} ms vs original",
                f"{rr['input_V']} V, {rr['corner']}, averaged, 4 ms open then 5 A. Original 82 kΩ network on the same board recovered in {float(rr['released_82k_recovery_ms']):.3f} ms",
                "results/matched-recovery/matched_recovery.csv",
                state="Tradeoff")
    dpath=ev/"damping/resonances.csv"
    if available(dpath,"Fitted and shorted filter peaks"):
        peaks=read(dpath)
        for config in ("fitted","shorted"):
            group=[q for q in peaks if q["case"]==config and q["test"]=="transfer"]
            for label,lo,hi in (("Main filter resonance",200,10000),("Film-bank mode",15000,35000)):
                rr=max((q for q in group if lo<=float(q["frequency_Hz"])<=hi),key=lambda q:float(q["bus_dB"]))
                add(label+" with damping resistors "+config,f"{float(rr['bus_dB']):.3f} dB at {float(rr['frequency_Hz'])/1000:.3f} kHz",
                    "AC voltage gain","", "60 V, 5 A, identical film capacitors and routed returns","results/damping/resonances.csv")
    damp=ev/"damping/resistor_losses.csv"
    if available(damp,"Three film damping resistors, full-load loss"):
        for rr in read(damp):
            add("Total film damping resistor loss",f"{float(rr['RFD_total_uW']):.4f} µW","Report","",
                f"{rr['line_V']} V, 5 A, measured branch RMS currents","results/damping/resistor_losses.csv")
    caps=ev/"output_bank_and_stress/output_bank_tolerance.csv"
    if available(caps,"Routed full-load output capacitor current"):
        bank=read(caps)
        if any(rr["board_sha256"]!=board for rr in bank):raise ValueError("Output bank from wrong board")
        for ref in ("C3","C7","C8","C9","C10"):
            rr=max((r for r in bank if r["reference"]==ref),key=lambda q:float(q["AC_rms_A"]))
            check("Worst output capacitor ripple current, "+ref,float(rr["AC_rms_A"]),"A",float(rr["rated_hot_100kHz_A"]),"<",
                f"{rr['input_V']} V, 5 A, {rr['corner']}, extracted five-way impedance. Rating at 100 kHz and 105 °C",
                "results/output_bank_and_stress/output_bank_tolerance.csv")
    guarded=ev/"output_bank_and_stress/secondary_guard_individual.csv"
    if available(guarded,"ST rectifier model, hot and transformer leakage stress"):
        stress=read(guarded)
        if any(rr["board_sha256"]!=board for rr in stress):raise ValueError("Wrong board for ST rectifier stress")
        for ref in ("D1","D2"):
            rr=max((q for q in stress if q["component"]==ref),key=lambda q:float(q["peak_V"]))
            check(f"Guarded {ref} reverse voltage",float(rr["peak_V"]),"V",120,"<",
                f"60 V, 5 A, ST card at {rr['temp_C']} °C, {rr['each_secondary_path_nH']} nH per half-secondary",
                "results/output_bank_and_stress/secondary_guard_individual.csv")
    forced=ev/"output_bank_and_stress/forced_Q1_Q4_60V.csv"
    if available(forced,"Seventeen 60 V forced switch events"):
        records=read(forced)
        if len(records)!=34 or any(rr["PCB"]!=board for rr in records):raise ValueError("Incomplete 60 V bridge vector set")
        for ref in ("Q1","Q2","Q3","Q4"):
            vv=lambda row:max(float(row["max_die_V"]),float(row["max_terminal_V"]))
            rr=max((q for q in records if q["reference"]==ref),key=vv)
            check(f"Largest forced-switch VDS, {ref}",vv(rr),"V",200,"<",
                f"60 V, {rr['fixture']}, {rr['witness']}; larger of die and terminal voltage",
                "results/output_bank_and_stress/forced_Q1_Q4_60V.csv")
    envelope=ev/"output_bank_and_stress/high_line_device_envelope.csv"
    if available(envelope,"60 V device voltage across the complete converter, detailed and forced cases"):
        stress=read(envelope)
        if {r["reference"] for r in stress}!={"Q1","Q2","Q3","Q4","D1","D2"} or any(r["board_sha256"]!=board or not r.get("warmed_nominal_peak_V") for r in stress):
            raise ValueError("Missing or stale long-run device voltage measurements")
        for r in stress:
            check(f"Highest observed {r['reference']} voltage, all 60 V fixtures",float(r["worst_observed_V"]),"V",float(r["rating_V"]),"<",
                r["limiting_fixture"]+", "+r["conditions"],"results/output_bank_and_stress/high_line_device_envelope.csv")
    slew=ev/"output_bank_and_stress/forced_slew/recovery_edge_envelope.csv"
    if available(slew,"Recovery edge slew on the extracted bridge"):
        for rr in read(slew):
            if rr["board_sha256"]!=board:raise ValueError("Unmatched recovery waveform")
            add(f"Switch edge {rr['metric']} at {rr['node']}",f"{float(rr['value_V_per_ns']):.3f} V/ns",
                "12 V/ns ST diode-recovery rating at its specified test conditions","",
                f"{rr['J1_V']} V, {rr['device']}, {rr['fixture']}, {rr['case']}. Current slew differs from the datasheet test",
                "results/output_bank_and_stress/forced_slew/recovery_edge_envelope.csv",state="Conditional rating")
    volts=ev/"power/transformer_volt_seconds.csv"
    if available(volts,"Transformer volt-seconds"):
        for v in (40,50,60):
            sample=[rr for rr in read(volts) if int(rr["input_V"])==v]
            row=max(sample,key=lambda x:abs(float(x["net_Vus"])))
            add("Transformer positive / negative volt-seconds",f"{float(row['positive_Vus']):.4f} / {float(row['negative_Vus']):.4f} Vµs",
                "Report worst imbalance", f"Net {float(row['net_Vus']):+.4f} Vµs",f"{v} V, 5 A, full cycle starting at {row['start_ms']} ms",
                "results/power/transformer_volt_seconds.csv")
    for sub,field,title,unit,limit,op in (("device_stress","die_peak_V","Peak device voltage","V",None,"<"),
            ("thermal_estimates","junction_C","Estimated junction temperature","°C",125,"<"),
            ("magnetics","T1_abs_peak_mT","ETD34 peak flux density","mT",150,"<"),
            ("magnetics","L1_ripple_A","ETD29 peak-to-peak ripple","A",None,None),
            ("magnetics","L1_max_A","ETD29 full-load peak current","A",8.5,"<"),
            ("magnetics","L1_peak_mT","ETD29 peak flux density","mT",300,"<"),
            ("current_sense","ramp_slope_mV_per_us","Compensation ramp slope","mV/µs",None,None),
            ("current_sense","guarded_comparator_headroom_V","Current sense headroom","V",0,">"),
            ("two_supply_efficiency","two_supply_efficiency_estimate_percent","Estimated two-supply efficiency","%",None,None)):
        path=ev/("power/"+sub+".csv")
        if not available(path,title):continue
        for rr in read(path):
            v=int(rr["input_V"]);cond=f"{v} V, 5 A";name=title
            if sub in ("thermal_estimates","device_stress"):name+=" "+rr["part"]
            value=float(rr[field]);source=f"results/power/{sub}.csv";lim=limit
            if sub=="thermal_estimates":cond+="; "+rr["basis"]
            if sub=="device_stress":
                value=max(value,float(rr["terminal_peak_V"]));lim=float(rr["rating_V"]);cond+="; regulated switching"
            if lim is None:
                e_value=f"{float(old[v]['choke_ripple_A']):.3f} A" if field=="L1_ripple_A" else "—"
                f_value="—"
                if sub=="two_supply_efficiency":
                    e_value=f"{float(efficiencies[v]['efficiency_estimate_pct']):.3f}%"
                    f_value=f"{first[v]['estimated_efficiency_pct']:.3f}%"
                add(name,f"{value:.3f} {unit}","Report","",cond,source,e=e_value,f=f_value)
            else:check(name,value,unit,lim,op,cond,source)
    mfile=ev/"power/magnetics.csv"
    if mfile.is_file():
        for rr in read(mfile):
            v=rr["input_V"];cond=f"{v} V, 5 A, settled native switched waveform"
            swing=float(rr["T1_max_mT"])-float(rr["T1_min_mT"])
            check("ETD34 bipolar flux swing",swing,"mT",300,"≤",cond,"results/power/magnetics.csv")
            add("ETD29 peak-to-ripple current ratio",f"{float(rr['L1_peak_to_ripple_ratio']):.2f}",
                "Mini 2 winding design guide, 2–3 at the design point","",cond,"results/power/magnetics.csv")
    sf=ev/"power/current_sense.csv"
    if sf.is_file():
        for rr in read(sf):
            add("Current-sense shunt / amplifier / artificial ramp",
                f"{1e3*float(rr['peak_shunt_V']):.2f} mV / {float(rr['peak_current_amp_V']):.4f} V / {1e3*(float(rr['ramp_max_V'])-float(rr['ramp_min_V'])):.2f} mV p–p",
                "Measured at the settled operating point","",f"{rr['input_V']} V, 5 A","results/power/current_sense.csv")
    floordata=ev/"choke-hot-floor/L1_hot_floor_fit.csv"
    if available(floordata,"ETD29 model against the 100 °C incremental-inductance floors"):
        for rr in read(floordata):
            bias=float(rr["bias_A"])
            if bias not in (6.5,8.5):continue
            limit={6.5:9.72,8.5:9.14}[bias]
            add("ETD29 incremental inductance model at hot bias",f"{float(rr['incremental_uH']):.6f} µH",
                f"{limit:.2f} µH hot design floor",f"{float(rr['incremental_uH'])-limit:+.6f} µH",
                f"{rr['model']}, {bias:.2f} A, 100 °C design condition","results/choke-hot-floor/L1_hot_floor_fit.csv",state="Model input")
            if bias==8.5:
                check("ETD29 calculated flux density at 8.50 A",1000*float(rr["B_T_on_Amin"]),"mT",300,"≤",
                    f"{rr['model']}, six turns, minimum core area","results/choke-hot-floor/L1_hot_floor_fit.csv")
    floor_run=ev/"choke-hot-floor/L1_floor_overload_comparison.csv"
    if available(floor_run,"High-line overload with the exact two-point choke model"):
        for rr in read(floor_run):
            if rr["board_sha256"]!=board:raise ValueError("Choke sensitivity belongs to a different PCB")
            check("Complete overload peak at the magnetic-model bounds",float(rr["eng_peak_output_current"]),"A",8.5,"<",
                f"60 V, 1.20 Ω overload, {rr['model']}","results/choke-hot-floor/L1_floor_overload_comparison.csv")
    a.out.mkdir(parents=True,exist_ok=True)
    csvout(a.out/"Comparison.csv",rows)
    (a.out/"comparison_status.json").write_text(json.dumps(dict(board_SHA256=board,completed_rows=len(rows),
        failed=[r for r in rows if r["Disposition"]=="Fail"],unscored=missing,
        open_checks=[r for r in rows if r["Disposition"]=="Open"]),indent=2))


if __name__=="__main__":
    main()
