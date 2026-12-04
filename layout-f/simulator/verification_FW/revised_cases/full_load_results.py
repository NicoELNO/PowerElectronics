"""Join final 40 ms switched currents, individual device waveforms and the group's two-supply loss budget."""
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np

from build_cases import HERE, ROOT, digest
from read_regulation_window import read_regulation_window
from loss_budget import substitute
from run import csvout
sys.path.insert(0,str(HERE.parent/"power"))
from power_results import inductor, l1_characteristics
from thermal_plate import Plate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("work","regulated","params","energy","out"):
        p.add_argument("--"+arg,type=Path,required=True)
    p.add_argument("--e-boundary",type=Path,required=True,help="Matched Layout E terminal and stored-energy replay")
    p.add_argument("--pre-event-40",type=Path,help="Original 40 V source and receipt covering the full-load window")
    p.add_argument("--lines",type=int,choices=(40,50,60),nargs="+",default=(40,50,60),
                   help="Score the specified completed input voltages. The complete comparison uses all three.")
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    route=json.loads(a.params.read_text(encoding="utf-8-sig"))
    board=route["board_sha256"]
    with a.energy.open(encoding="utf-8-sig") as file:
        storage={int(r["input_V"]):r for r in csv.DictReader(file)}
    with a.e_boundary.open(encoding="utf-8-sig") as file:
        e_stage={int(r["input_V"]):r for r in csv.DictReader(file)}
    if set(storage)!={40,50,60} or set(e_stage)!={40,50,60}:raise ValueError("Both power replays require all three input voltages")
    with (ROOT/"simulation_FW/source/Layout_E_full_load_efficiency.csv").open(encoding="utf-8-sig") as file:
        baseline={int(r["input_V"]):r for r in csv.DictReader(file)}
    thermal=[]; semis=[]; mag=[]; timing=[]; loss=[]; parts=[]; senses=[]; caps=[]
    plate=Plate(True,.5)
    hs2=np.array([plate.solve(65.052,np.eye(4)[i])[0] for i in range(4)]).T
    for volts in sorted(set(a.lines)):
        detailed=a.work/"power"/str(volts)
        regulated=a.regulated/str(volts)
        cfg=json.loads((detailed/"conditions.json").read_text())
        regcfg=json.loads((regulated/"conditions.json").read_text())
        s=json.loads((detailed/"metrics.json").read_text())
        r,window_method=read_regulation_window(regulated,board,a.pre_event_40)
        R=lambda key:float(r[key])
        for part,key in (("C3","c3"),("C7","bulk1"),("C8","bulk2"),("C9","bulk3"),("C10","bulk4")):
            rms=s[f"cap_{key}_rms_a"]
            mpn="25SVPG150M" if part=="C3" else "20SVPF560M"
            rating=4.2 if part=="C3" else 5.4
            caps.append(dict(input_V=volts,PCB=board,reference=part,full_load_rms_A=rms,
                rating_A_at_100kHz_105C=rating,headroom_A=rating-rms,
                manufacturer_source=f"https://industrial.panasonic.com/ww/products/pt/os-con/models/{mpn}"))
        if (cfg["parent_or_routed_board"]!=board or regcfg["board_sha256"]!=board
                or cfg["deck_sha256"]!=digest(detailed/"case.cir")):
            raise ValueError(f"{volts} V: final-board or case fingerprints do not match")
        if s["end_time"]<.00079999 or R("end_time")<.040:
            raise ValueError(f"{volts} V measured power window did not finish")
        if abs(s["mean_j2"]-R("mean_j2"))>.12:
            raise ValueError(f"{volts} V detailed fixture outside the ±1% regulated operating band")
        deck=(regulated/"case.cir").read_text(encoding="latin1")
        # 14 turns and conservative ETD34 central area, as used in the report.
        lmag=inductor(deck,"Lmag")
        flux=lmag*np.array([R("eng_imag_min"),R("eng_imag_max")])/(14*91.6e-6)
        low=R("eng_choke_current_min");high=R("eng_choke_current_max")
        l0,beta,linc=l1_characteristics(deck)
        pk=max(abs(flux))
        mag.append(dict(input_V=volts,PCB=board,J2_V=R("mean_j2"),Lmag_uH=lmag*1e6,
            T1_min_mT=flux[0]*1000,T1_max_mT=flux[1]*1000,T1_abs_peak_mT=pk*1000,
            headroom_to_150mT=(.15-pk)*1000,headroom_to_300mT_swing=(.30-np.ptp(flux))*1000,
            L1_min_A=low,L1_max_A=high,L1_ripple_A=high-low,L1_rms_A=R("eng_choke_rms"),
            L1_peak_to_ripple_ratio=high/(high-low),L1_differential_uH_at_6p5A=linc(6.5),L1_differential_uH_at_8p5A=linc(8.5),
            L1_peak_mT=l0*max(abs(R("eng_flux_state_min")),abs(R("eng_flux_state_max")))/(6*71e-6)*1000))
        for i in range(10):
            pos=R(f"eng_cycle{i}_vpp_vs")*1e6;neg=R(f"eng_cycle{i}_vpn_vs")*1e6
            timing.append(dict(input_V=volts,start_ms=39.9+i*.01,positive_Vus=pos,negative_Vus=neg,net_Vus=pos+neg))
        senses.append(dict(input_V=volts,peak_shunt_V=R("eng_shunt_v_max"),peak_current_amp_V=R("eng_sense_v_max"),
            ramp_min_V=R("eng_ramp_v_min"),ramp_max_V=R("eng_ramp_v_max"),ramp_slope_mV_per_us=22.5,
            guarded_comparator_headroom_V=R("eng_triphead_v_min"),ILIM_peak_V=R("eng_ilim_v_max")))
        q=np.array([s[f"eng_q{i}_die_w"] for i in range(1,5)])
        diodes=np.array([s[f"eng_d{i}_loss_w"] for i in (1,2)])
        for i,w in enumerate(q,1):
            top=s[f"eng_q{i}_die_v"];lead=s[f"eng_q{i}_physical_lead_v"]
            semis.append(dict(input_V=volts,part=f"Q{i}",analysis="regulated switching",die_peak_V=top,
                terminal_peak_V=lead,rating_V=200,headroom_V=200-max(lead,top),die_loss_W=w))
        for i,w in enumerate(diodes,1):
            v=s[f"eng_d{i}_peak_reverse_v"]
            semis.append(dict(input_V=volts,part=f"D{i}",analysis="regulated switching",die_peak_V=v,
                terminal_peak_V=v,rating_V=120,headroom_V=120-v,die_loss_W=w))
        for i,rise in enumerate(hs2@q):
            junction=50+rise+q[i]*(1+3.1)
            thermal.append(dict(input_V=volts,part=f"Q{i+1}",sink="HS2",basis="calculated, 1 m/s duct inlet at 50 °C",
                loss_W=q[i],shared_W=q.sum(),base_C=50+rise,junction_C=junction,headroom_to_125C=125-junction))
        for i,w in enumerate(diodes):
            base=50+diodes.sum()*10
            junction=base+w*(8+1.7)
            thermal.append(dict(input_V=volts,part=f"D{i+1}",sink="HS1",basis="calculated, 50 °C local air, 10 K/W shared sink, 8 K/W per insulating interface",
                loss_W=w,shared_W=diodes.sum(),base_C=base,junction_C=junction,headroom_to_125C=125-junction))
        e=baseline[volts]
        # Retain the former lumped/source-side calculation as a sensitivity.
        # The main estimate below uses board-side boundaries and separately
        # replaces the E input, J7 and secondary-feedback contributions.
        e_residual=float(e["updated_full_loss_estimate_W"])-(float(e["routed_main_W"])+float(e["routed_aux_W"])-float(e["routed_load_W"]))
        adjusted_residual=e_residual+13*(.029631-.014)
        j1=s["eng_connector_w"];j7gate=s["eng_bridge_gate_driver_j7_w"];j2=s["eng_output_w"]
        energy=storage[volts]
        if energy["PCB"]!=board or energy["parent_sha256"]!=cfg["deck_sha256"]:
            raise ValueError(f"{volts} V energy replay uses a different detailed case")
        # A declining output capacitor bank supplies part of the load during
        # a short device-level run. Remove its signed rate of change and that
        # of the other principal energy stores before interpreting loss.
        storage_w=float(energy["total_storage_energy_change_W"])
        loss_native=j1+j7gate-j2-storage_w
        regulated_out=R("mean_j2")*5
        legacy_total_loss=adjusted_residual+loss_native
        budget=substitute(volts,e_stage[volts],energy,r)
        budget.update(full_load_window_evidence=window_method,native_full_load_case_end_s=R("end_time"))
        # Independent check on the original group's calibrated system budget
        # at rated load. Only explicitly changed loss terms are substituted.
        ri=R("iguard_rms"); rf=R("ifilter_rms")
        film_path=sum(R(f"ifilm{i}_rms")**2*(.035+route["film_trace_mohm"][i-1]*.001) for i in (1,2,3))
        anchored_loss=(float(e["updated_full_loss_estimate_W"])-ri**2*.031*10/(10+.031)+R("ploss_bypass")
             +ri**2*route["guard_mohm"]*.001+rf**2*route["filter_mohm"]*.001+film_path
             +s["eng_ipri_rms"]**2*route["bridge_delta"]["R_ohm"]+13*(.029631-.014)
             +R("eng_lcon_winding_vrms")**2/1082+R("secondary_assist_load_w"))
        loss.append(dict(**budget,
            historical_E_source_side_aggregate_residual_W=e_residual,
            historical_aggregate_system_loss_estimate_W=legacy_total_loss,
            historical_aggregate_efficiency_percent=100*regulated_out/(regulated_out+legacy_total_loss),
            independent_E_substitution_loss_W=anchored_loss,
            independent_E_substitution_efficiency_percent=100*regulated_out/(regulated_out+anchored_loss),
            raw_stage_efficiency_percent=100*j2/(j1+j7gate)))
        damp=sum(.015*R(f"ifilm{i}_rms")**2 for i in (1,2,3))
        lcon_with_access=ri**2*route["guard_mohm"]*.001
        lfil_with_access=rf**2*route["filter_mohm"]*.001
        winding_ac=R("eng_lcon_winding_vrms")**2/1082
        parts.append(dict(input_V=volts,connector_winding_copper_W=R("iguard_rms")**2*route["guard_component"]["R_winding_125C_mohm"]*.001,
            LCON1_hot_series_with_copper_and_joints_W=lcon_with_access,LFIL1_hot_series_with_copper_and_joints_W=lfil_with_access,
            estimated_winding_core_Rp_W=winding_ac,bypass_path_W=R("ploss_bypass"),
            film_bank_ESR_dampers_and_copper_W=film_path,
            modeled_added_input_filter_passive_loss_W=lcon_with_access+lfil_with_access+winding_ac+film_path,
            three_film_dampers_W=damp,primary_reference_pullup_W=R("primary_ref5_pullup_w"),
            secondary_feedback_branch_W=R("secondary_rf3_branch_w"),secondary_assist_W=R("secondary_assist_load_w"),
            primary_RC1_W=R("rc1_w"),primary_RC2_W=R("rc2_w"),bypass_driver_input_W=13*.029631))
    for name,data in (("magnetics",mag),("transformer_volt_seconds",timing),("current_sense",senses),("device_stress",semis),
                      ("thermal_estimates",thermal),("two_supply_efficiency",loss),("component_losses",parts),
                      ("output_capacitor_currents",caps)):
        csvout(a.out/(name+".csv"),data)


if __name__=="__main__":
    main()
