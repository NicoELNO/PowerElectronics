"""Reduce the final native FW simulation logs and compute power, magnetic and installed-sink estimates."""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

from thermal_plate import Plate


ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]


def write(name, rows):
    with (ROOT/name).open('w', encoding='utf-8', newline='') as f:
        writer=csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def read_case(work, group, line):
    path = work/'cases'/group/str(line)
    log = (path/'run.log').read_text(encoding='latin1')
    if re.search(r'doAnalyses.*timestep|fatal error|simulation\(s\) aborted',log,re.I):
        raise RuntimeError(f'{path} incomplete')
    metrics={name.lower():float(value) for name,value in re.findall(r'(?im)^([a-z][a-z0-9_]+)\s*=\s*([-+.\deE]+)',log)}
    return metrics, (path/'case.cir').read_text(encoding='latin1'),hashlib.sha256((path/'case.cir').read_bytes()).hexdigest()


def inductor(d, name):
    token=re.search(rf'(?im)^{name}\s+\S+\s+\S+\s+([0-9.e+-]+)([unm]?)\b',d)
    return float(token[1])*{'u':1e-6,'n':1e-9,'m':1e-3,'':1}[token[2]]


def l1_characteristics(d):
    l0=1/float(re.search(r'(?im)^Gflux 0 phi x lx ([.\de+\-]+)',d)[1])
    beta=float(re.search(r'(?im)^Bchoke[^\n]*?\+([.\de+\-]+)\*V\(phi\)\^3',d)[1])
    def response(amps):
        phi=brentq(lambda p:p+beta*p**3-amps,0,25)
        return l0/(1+3*beta*phi**2)*1e6
    return l0,beta,response


def force_detail():
    rows=[]
    base=PROJECT/'verification_FW/bridge/forced'
    for folder in sorted((base/'60V').glob('*/*')):
        if not (folder/'waveform.csv').exists():continue
        data=np.genfromtxt(folder/'waveform.csv',names=True,delimiter=',')
        deck=(folder/'case.cir').read_text(encoding='latin1')
        if 'LpcV1 bus' in deck: names=('Q1','Q2')
        elif 'LpcV3 bus' in deck: names=('Q3','Q4')
        else: raise ValueError(folder)
        for side,ref in zip(('H','L'),names):
            rows.append(dict(input_V=60, reference=ref, family=folder.parent.name, fixture=folder.name,
                             die_VDS_V=max(data['Vds_die_'+side]),physical_lead_VDS_V=max(data['Vds_lead_'+side])))
    if rows:write('bridge_individual_60V.csv',rows)
    return rows


def hs1_closure():
    ambient,each,rjc,max_j,max_tab=50.,2.2,1.7,125.,121.
    rows=[]
    for rcs,rsa in [(8.,10.),(8.,12.),(10.,10.),(10.,12.)]:
        shared=2*each
        base=ambient+shared*rsa
        case=base+each*rcs
        junction=case+each*rjc
        rows.append(dict(input='matched diode design heat load',local_air_C=ambient,each_D1_D2_W=each,
                         installed_case_to_sink_K_W=rcs,installed_sink_to_air_K_W=rsa,estimated_base_C=base,
                         estimated_tab_C=case,estimated_junction_C=junction,tab_limit_C=max_tab,junction_limit_C=max_j,
                         resistance_budgets_met=(rcs<=8 and rsa<=10),
                         soak_status=('temperature screen passed, installed measurement pending' if case<=max_tab and junction<=max_j else 'above temperature limits'),
                         largest_Rsa_at_given_Rcs_for_Tj125_K_W=(max_j-ambient-each*(rcs+rjc))/shared,
                         largest_Rsa_at_given_Rcs_for_tab121_K_W=(max_tab-ambient-each*rcs)/shared,
                         largest_Rcs_at_given_Rsa_for_Tj125_K_W=(max_j-ambient-shared*rsa)/each-rjc,
                         largest_Rcs_at_given_Rsa_for_tab121_K_W=(max_tab-ambient-shared*rsa)/each,
                         maximum_equal_diode_power_for_Tj125_W=(max_j-ambient)/(2*rsa+rcs+rjc),
                         maximum_equal_diode_power_for_tab121_W=(max_tab-ambient)/(2*rsa+rcs)))
    write('HS1_installed_closure.csv',rows)
    return rows


def detailed_magnetics(work):
    results=[]
    for line in (40,50,60):
        r,d,digest=read_case(work,'power',line)
        factor=inductor(d,'Lmag')/(14*91.6e-6)
        low=r['eng_imag_min']*factor
        high=r['eng_imag_max']*factor
        results.append(dict(input_V=line,window_us='700â€“800',positive_Vus_per_cycle=r['eng_vpp_vs']*1e5,
                            negative_Vus_per_cycle=r['eng_vpn_vs']*1e5,signed_Vus_per_cycle=r['eng_vp_vs']*1e5,
                            minimum_B_T=low,maximum_B_T=high,swing_T=high-low,
                            absolute_peak_headroom_to_0p15T=.15-max(abs(high),abs(low)),
                            pp_headroom_to_0p30T=.30-(high-low),case_sha256=digest))
    write('detailed_switched_T1_check.csv',results)
    return results


def analyze(work, regulated_work=None):
    hs1_closure()
    detailed_magnetics(work)
    floor_case=ROOT/'L1_60V_exact_fit_overload'
    if (floor_case/'run.log').exists():
        from l1_floor_check import score
        score(work/'cases/overload/60',floor_case)
    p=json.loads((PROJECT/'extraction_FW/results/routed.json').read_text(encoding='utf-8'))
    baseline={int(r['input_V']):r for r in csv.DictReader((PROJECT/'simulation_FW/source/Layout_E_full_load_efficiency.csv').open(encoding='utf-8-sig'))}
    mag=[];periods=[];senses=[];semi=[];eff=[];loss=[];thermal=[];over=[];hashes=[];rated=60.
    force=force_detail()
    plate=Plate(True,.5)
    # 65.052 W/(mÂ² K) was fitted at 1 m/s to Alpha's uncut N60-20B 1.32 K/W curve.
    # Four unit sources give the full thermal spreading/coupling transfer matrix.
    mats={factor:np.array([plate.solve(65.052*factor,np.eye(4)[i])[0] for i in range(4)]).T for factor in [1.,.75,.60]}
    for line in (40,50,60):
        reg,rd,rs=read_case(regulated_work or work,'regulated',line)
        detail,dd,ds=read_case(work,'power',line)
        fault,od,os=read_case(work,'overload',line)
        assert all(re.search(rf'(?m)^Ccross{n} j1protected ',rd) for n in (15,16,17)), 'Use the final routed RAW-land deck for parasitic capacitances'
        assert reg['end_time']>=.039999 and detail['end_time']>=.00079999
        assert reg['eng_imag_max']>reg['eng_imag_min'] and reg['eng_choke_current_min']>0
        hashes.append(dict(input_V=line,routed_board=p['board_sha256'],regulated=rs,power=ds,overload=os))
        lm=inductor(rd,'Lmag');l0,beta,linc=l1_characteristics(rd)
        conversion=lm/(14*91.6e-6)
        bmax=reg['eng_imag_max']*conversion;bmin=reg['eng_imag_min']*conversion
        mag.append(dict(input_V=line,T1_Lm_uH=lm*1e6,T1_min_area_mm2=91.6,T1_pos_Vus_per_cycle=reg['eng_vpp_vs']*1e5,
                        T1_neg_Vus_per_cycle=reg['eng_vpn_vs']*1e5,
                        T1_signed_Vus_per_cycle=reg['eng_vp_vs']*1e5,T1_Bmin_T=bmin,T1_Bmax_T=bmax,
                        T1_peak_abs_B_T=max(abs(bmin),abs(bmax)),T1_peak_margin_to_0p150T_design_T=.150-max(abs(bmin),abs(bmax)),
                        T1_swing_margin_to_0p300T_design_T=.300-(bmax-bmin),T1_peak_margin_to_N97_100C_T=.410-max(abs(bmin),abs(bmax)),
                        T1_Bpkpk_T=bmax-bmin,T1_mag_avg_A=reg['eng_imag_avg'],T1_primary_rms_A=reg['eng_ipri_rms'],
                        D1_branch_rms_A=reg['eng_isec1_rms'],D2_branch_rms_A=reg['eng_isec2_rms'],
                        L1_min_area_mm2=71.,L1_L0_uH=l0*1e6,L1_Linc_6p5A_uH=linc(6.5),L1_Linc_8p5A_uH=linc(8.5),
                        L1_min_A=reg['eng_choke_current_min'],L1_max_A=reg['eng_choke_current_max'],
                        L1_pp_A=reg['eng_choke_current_max']-reg['eng_choke_current_min'],L1_rms_A=reg['eng_choke_rms'],
                        Kr_L1_peak_over_pp=reg['eng_choke_current_max']/(reg['eng_choke_current_max']-reg['eng_choke_current_min']),
                        L1_Bpeak_T=l0*max(abs(reg['eng_flux_state_min']),abs(reg['eng_flux_state_max']))/(6*71e-6)))
        for i in range(10):
            pos=reg[f'eng_cycle{i}_vpp_vs']*1e6;neg=reg[f'eng_cycle{i}_vpn_vs']*1e6
            periods.append(dict(input_V=line,cycle=i+1,start_ms=39.9+i*.01,positive_Vus=pos,negative_Vus=neg,signed_Vus=pos+neg))
        shunt=float(re.search(r'(?im)^Rsense ret 0 ([\d.e+\-]+)',rd)[1])
        senses.append(dict(input_V=line,modeled_Rsense_ohm=shunt,max_shunt_V=reg['eng_shunt_v_max'],
                          peak_primary_return_A=reg['eng_shunt_v_max']/shunt,
                          primary_winding_max_A=reg['eng_ipri_max'],primary_winding_min_A=reg['eng_ipri_min'],
                          sense_filtered_min_V=reg['eng_sense_v_min'],
                          sense_filtered_max_V=reg['eng_sense_v_max'],artificial_ramp_min_V=reg['eng_ramp_v_min'],
                          artificial_ramp_max_V=reg['eng_ramp_v_max'],ramp_slope_V_us=22.5e-3,
                          normal_control_command_min_V=reg['eng_cmd_v_min'],normal_control_command_max_V=reg['eng_cmd_v_max'],
                          guard_trip_headroom_V=reg['eng_triphead_v_min'],ILIM_peak_V=reg['eng_ilim_v_max'],
                          margin_to_0p95V_independent_ILIM_V=.95-reg['eng_ilim_v_max']))
        fl0,_beta,_response=l1_characteristics(od)
        over.append(dict(input_V=line,load_event='5 A CC to 1.2 ohm over 1 us at t=5 ms (10 A demand at 12 V)',I_L1_peak_A=fault['eng_peak_output_current'],
                        headroom_to_8p50_A=8.50-fault['eng_peak_output_current'],
                        L1_Bpeak_T=fl0*abs(fault['eng_peak_flux_state'])/(6*71e-6),
                        peak_primary_shunt_A=fault['eng_peak_shunt_a'],peak_shunt_V=fault['eng_peak_shunt_v'],
                        minimum_guard_headroom_V=fault['eng_guard_min'],ILIM_peak_V=fault['eng_peak_ilim'],
                        comparator_at_s=fault.get('comparator_at'),latch_at_s=fault.get('latch_at'),
                        fault_level_V=fault['event_fault']))
        qwatts=np.array([detail[f'eng_q{i}_die_w'] for i in range(1,5)])
        dwatts=np.array([detail[f'eng_d{i}_loss_w'] for i in (1,2)])
        for i in range(1,5):
            g=[r for r in force if r['reference']==f'Q{i}'] if line==60 else []
            semi.append(dict(input_V=line,reference=f'Q{i}',steady_die_V=detail[f'eng_q{i}_die_v'],steady_physical_lead_V=detail[f'eng_q{i}_physical_lead_v'],
                             forced_die_V=max((r['die_VDS_V'] for r in g),default=''),forced_physical_lead_V=max((r['physical_lead_VDS_V'] for r in g),default=''),
                             threshold_V=200,steady_die_loss_W=qwatts[i-1],drain_RMS_A=detail[f'eng_q{i}_rms_a']))
        for i in (1,2):
            semi.append(dict(input_V=line,reference=f'D{i}',steady_die_V='',steady_physical_lead_V=detail[f'eng_d{i}_peak_reverse_v'],
                             forced_die_V='',forced_physical_lead_V='',threshold_V=120,steady_die_loss_W=dwatts[i-1],
                             drain_RMS_A=detail[f'eng_isec{i}_rms']))
        for f,mat in mats.items():
            rises=mat@qwatts
            for i,(q,rise) in enumerate(zip(qwatts,rises),1):
                thermal.append(dict(input_V=line,power_basis='FW switched',part=f'Q{i}',sink='HS2',boundary='50C duct inlet at 1m/s',retained_h=f,
                                    device_W=q,shared_W=qwatts.sum(),inlet_C=50.,base_C=50+rise,case_C=50+rise+q,
                                    junction_C=50+rise+q*(1+3.1),target_junction_C=125.,effective_hottest_base_K_W=max(rises)/qwatts.sum()))
        for rcs,rsa in [(8.,10.),(8.,12.),(10.,10.),(10.,12.)]:
            base=50+dwatts.sum()*rsa
            for i,dw in enumerate(dwatts,1):
                thermal.append(dict(input_V=line,power_basis='FW switched',part=f'D{i}',sink='HS1',boundary=f'case-to-base {rcs:g} K/W, shared sink-to-air {rsa:g} K/W',
                                    retained_h='',device_W=dw,shared_W=dwatts.sum(),inlet_C=50.,base_C=base,case_C=base+dw*rcs,
                                    junction_C=base+dw*(rcs+1.7),target_junction_C=125.,effective_hottest_base_K_W=rsa))
        # Use the same nonideal corrected 60 W loss basis as the system summary. Both J1 and J7 are in the baseline.
        ri=reg['iguard_rms']; rf=reg['ifilter_rms']; pri=detail['eng_ipri_rms']
        removed=ri**2*(.031*10/(10+.031))
        guard=ri**2*p['guard_mohm']*.001
        filt=rf**2*p['filter_mohm']*.001
        films=sum(reg[f'ifilm{i}_rms']**2*(.035+p['film_trace_mohm'][i-1]*.001) for i in (1,2,3))
        dc_change=pri**2*p['bridge_delta']['R_ohm']; incremental_J7=13*(.029631-.014)
        core_loss = reg['eng_lcon_winding_vrms']**2 / 1082
        total_loss=float(baseline[line]['updated_full_loss_estimate_W'])-removed+reg['ploss_bypass']+guard+filt+films+dc_change+incremental_J7+core_loss
        loss.append(dict(input_V=line,primary_rms_A=pri,connector_rms_A=ri,filter_rms_A=rf,Q1_to_Q4_terminal_W=qwatts.sum(),
                         D1_D2_terminal_W=dwatts.sum(),FW_connector_choke_and_access_W=guard,FW_filter_choke_and_access_W=filt,
                         FW_3_film_R_ESR_access_W=films,FW_bypass_W=reg['ploss_bypass'],removed_AQZ_parallel_10ohm_W=removed,
                         incremental_primary_copper_vs_E_W=dc_change,incremental_J7_W=incremental_J7,LCON1_winding_Vrms=reg['eng_lcon_winding_vrms'],
                         LCON1_manufacturer_Rp_loss_W=core_loss,E_full_loss_W=float(baseline[line]['updated_full_loss_estimate_W']),
                         FW_full_loss_estimate_W=total_loss))
        gate_j7=detail['eng_bridge_gate_driver_j7_w']
        # 128 mA previous allocation less the 14 mA relay LED and 40+12 mA gate/driver allocation leaves 62 mA.
        # Replace those two published allocations by simulated gate/driver consumption and the nominal TI transfer branch.
        j7_allocated=gate_j7+13*(.062+.029631)
        eff.append(dict(input_V=line,regulated_J1_partial_model_W=reg['eng_connector_w'],
                        detailed_J1_partial_model_W=detail['eng_connector_w'],bridge_driver_J7_measured_in_model_W=detail.get('eng_bridge_gate_driver_j7_w',''),
                        TPSI3052_typical_13V_J7_W=13*.029631,J7_design_supply_capacity_A=.154,
                        other_original_J7_budget_A=.062,mixed_J7_estimate_W=j7_allocated,
                        implied_corrected_J1_estimate_W=rated+total_loss-j7_allocated,
                        J2_regulated_W=reg['eng_output_w'],J2_detailed_W=detail['eng_output_w'],
                        calibrated_total_J1_plus_J7_estimate_W=rated+total_loss,full_loss_W=total_loss,full_eta_percent=100*rated/(rated+total_loss)))
    # Design reserve. These fixed loads come from the group's specified heatsink soak rather than from a switched waveform.
    for f,mat in mats.items():
        rises=mat@np.full(4,2.8)
        for i,rise in enumerate(rises,1):
            thermal.append(dict(input_V='',power_basis='4 x 2.8 W soak',part=f'Q{i}',sink='HS2',boundary='50C duct inlet at 1m/s',retained_h=f,
                                device_W=2.8,shared_W=11.2,inlet_C=50.,base_C=50+rise,case_C=50+rise+2.8,
                                junction_C=50+rise+2.8*(1+3.1),target_junction_C=125.,effective_hottest_base_K_W=max(rises)/11.2))
    for rcs,rsa in [(8.,10.),(8.,12.),(10.,10.),(10.,12.)]:
        for i in [1,2]:
            base=50+4.4*rsa
            thermal.append(dict(input_V='',power_basis='2 x 2.2 W soak',part=f'D{i}',sink='HS1',boundary=f'case-to-base {rcs:g} K/W, shared sink-to-air {rsa:g} K/W',
                                retained_h='',device_W=2.2,shared_W=4.4,inlet_C=50.,base_C=base,case_C=base+2.2*rcs,
                                junction_C=base+2.2*(rcs+1.7),target_junction_C=125.,effective_hottest_base_K_W=rsa))
    for n,r in [('magnetics.csv',mag),('volt_seconds_by_cycle.csv',periods),('current_sense.csv',senses),('overload_magnetics.csv',over),
                  ('individual_power_devices.csv',semi),('installed_thermal_estimates.csv',thermal),('loss_accounting.csv',loss),
                  ('dual_supply_efficiency.csv',eff),('source_deck_digests.csv',hashes)]:write(n,r)
    return mag,senses,over,thermal,eff


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,required=True,help='directory holding the final native cases/ and ngspice run logs')
    parser.add_argument('--regulated-work',type=Path,help='optional separate directory containing the final regulated sweeps')
    args=parser.parse_args()
    analyze(args.work,args.regulated_work)
