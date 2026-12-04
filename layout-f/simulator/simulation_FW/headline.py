"""Build the three-line release table using only successfully completed results."""
from pathlib import Path
import json
from summarize import rows,LINES,calc_timing
from run import HOME
def export(o,p):
    d={f.stem:rows(f) for f in o.glob('*.csv')}
    def at(group,key,val,**kw):
        return next((r for r in d.get(group,[]) if r.get(key)==val and all(r.get(k)==y for k,y in kw.items())),{})
    def pick(r,mapping):return {key:(r.get(k) if r.get(k)!="" else None) for key,k in mapping.items()}
    def selected(group,key,val):return [r for r in d.get(group,[]) if r.get(key)==val]
    dest=[]
    for v in LINES:
        r={'J1_V':v};receiver=at('receiver','line_V',v,kind='nominal');ref=at('reference','line_V',v);passive=at('passive_emissions_limits','line_V',v);ctrl=at('control_limits','line_V',v)
        r.update(E_nominal_200k_dBuV=ref.get('tone_dBuV'),FW_nominal_200k_dBuV=receiver.get('tone_dBuV'),nominal_FW_receiver_margin_dB=receiver.get('minimum_margin_dB'))
        worst=at("worst_receiver","line_V",v)
        r.update(pick(worst,{"coupled_limiter_Hz":"coupled_limiter_Hz","coupled_worst_margin_dB":"coupled_margin_dB"}))
        vwlim=at("vendor_limiting_receiver","line_V",v)
        r.update(pick(vwlim,{"manufacturer_hot_coupled_worst_margin_dB":"coupled_margin_dB",
                             "manufacturer_hot_coupled_limiter_Hz":"coupled_limiter_Hz"}))
        r.update(pick(passive,{'FW_passive_min_margin_dB':'remaining_dB','FW_passive_limiting_Hz':'at_Hz','additional_coherent_receiver_uVrms':'extra_coherent_receiver_uVrms'}))
        r.update(pick(ctrl,{'TypeII_worst_phase_deg':'fast_min_phase_deg','slow_worst_phase_deg':'slow_min_phase_deg','worst_minor_loop_ratio':'worst_abs_Zout_over_Zin','controller_corners':'sampled_cases','worst_clock_Hz':'limiting_osc_Hz','worst_load_A':'limiting_load_A'}))
        inj=at('protected_spice_injection','vin',v,family='nominal')
        r['nominal_TypeII_crossover_Hz']=inj.get('fast_fc_Hz')
        t=at('timing_summary','line_V',v)
        r.update(pick(t,{'direct_pulse_reserve_ns':'direct_ns','guarded_40V_ns':'guarded_ns','guarded_2p5A_ns':'guarded_2p5A_ns','guarded_no_baseline_credit_ns':'no_original_drop_credit_ns','bridge_incremental_commutation_ns':'bridge_inductance_debit_ns'}))
        z=at('precharge_limits','line_V',v)
        r.update(pick(z,{'coldplug_100ns_peak_A':'peak_100ns_A','coldplug_all_edges_peak_A':'peak_all_edge_A','coldplug_limit_A':'limit_A','coldplug_max_Vds_V':'max_block_V','coldplug_max_Vgs_V':'max_gate_V','nominal_READY_ms':'ready_typ_ms','adverse_READY_ms':'ready_slow_ms','RPRE_max_J':'energy_RPRE_max_J','normal_open_proof_mV':'proof_open_mV','normal_closed_proof_mV':'proof_closed_mV'}))
        edges=[x for x in selected('final_edge_with_catch','V',v)+selected('winding_timestep','V',v) if x['edge_us']==.01]
        r['coldplug_10ns_peak_A']=max((x['peak_A'] for x in edges),default=None)
        wl=selected('winding_limits','line_V',v)
        if wl:
            r.update(LCON_winding_peak_V=max(x['LCON_max_V'] for x in wl),LCON_winding_min_V=min(x['LCON_min_V'] for x in wl),LFIL_winding_peak_V=max(x['LFIL_max_V'] for x in wl),LFIL_winding_min_V=min(x['LFIL_min_V'] for x in wl))
        vw=at('vendor_receiver','line_V',v,mode='published')
        r['manufacturer_published_winding_200k_dBuV']=vw.get('tone_dBuV')
        vr=at('vendor_receiver','line_V',v,mode='hot')
        r['manufacturer_hot_winding_200k_dBuV']=vr.get('tone_dBuV')
        staged=[x for x in selected('ready_before_pwm','line_V',v) if x['fault']=='normal']
        r['earliest_READY_to_PWM_ms']=min((x['margin_after_READY_ms'] for x in staged if x['margin_after_READY_ms']!=''),default=None)
        r['latest_READY_to_PWM_ms']=max((x['margin_after_READY_ms'] for x in staged if x['margin_after_READY_ms']!=''),default=None)
        r['earliest_first_driver_half_amplitude_ms']=min((x['first_modeled_driver_half_amplitude_ms'] for x in staged if x['first_modeled_driver_half_amplitude_ms']!=''),default=None)
        reg=at('regulated','line_V',v);r.update(pick(reg,{'J2_V':'mean_j2','steady_fault_V':'fault','full_load_bus_V':'mean_bus'}));r['ripple_mVpp']=1000*reg['ripple_j2'] if reg else None
        load=at('load','line_V',v);r.update(pick(load,{'load_step_before_V':'j2before','load_release_rise_V':'rise_V','load_release_absolute_peak_V':'peak_release','return_minimum_V':'return_v_min','return_fault_V':'event_fault'}))
        ov=at('overload','line_V',v);r.update(pick(ov,{'overload_latch_s':'latch_at','overload_primary_peak_A':'event_primary','overload_choke_peak_A':'event_current','overload_fault_V':'event_fault'}))
        st=selected('startup','line_V',v);win=selected('startwindow','line_V',v)
        r['startup_worst_peak_J2_V']=max((x['peak'] for x in st),default=None) if len(st)==2 else None
        r['startup_90pct_range_ms']=[1000*min(x['at90'] for x in st),1000*max(x['at90'] for x in st)] if len(st)==2 else None
        r['startup_latch_peak_V']=max((x['event_fault'] for x in win),default=None) if len(win)==2 else None
        r['startup_switched_window_min_margin_mV']=1000*min(x['event_margin'] for x in win) if len(win)==2 else None
        eta=at('efficiency_estimate','line_V',v)
        r.update(pick(eta,{'estimated_efficiency_pct':'Layout_FW_eta_percent','incremental_input_loss_W':'net_input_increase_W','J7_incremental_W':'new_J7_minus_old_allowance_W'}))
        hf=at('power','line_V',v)
        r['MOSFET_VDS_peak_V']=max((hf['q'+str(i)+'pk'] for i in range(1,5)),default=None) if hf else None
        r['rectifier_reverse_peak_V']=max(hf['d1pk'],hf['d2pk']) if hf else None
        dest.append(r)
    for file,prefix in [('vendor_passive_emi.json','matched_hot_vendor'),('target_1836kHz.json','fixed_1p836MHz')]:
        if not (o/file).is_file():continue
        by_line={x['V']:x for x in json.loads((o/file).read_text())}
        for r in dest:
            q=by_line[r['J1_V']]
            r[prefix+'_worst_margin_dB']=q['margin_dB']
            r[prefix+'_limiter_Hz']=q['frequency_Hz']
    j7={}
    for mode in ('tracking','delayed','limited_delayed','charged_external_100uF'):
        selected_supply=[z for z in d.get('j7_connected_powerup',[]) if z['source_scenario']==mode]
        if selected_supply:
            limiting=max(selected_supply,key=lambda z:z['connector_peak_mA'])
            j7[mode]=dict(peak_mA=limiting['connector_peak_mA'],case=limiting['case'],
                          settled_mA=limiting['settled_J7_mA'])
    h=dict(board_sha256=p['board_sha256'],results_by_line=dest,J7_connected_source_boundaries=j7,source_tables=sorted(d),model_scope='Routed differential input, transfer-function and switched behavioral circuit simulations. Null means unavailable or inapplicable. Component tolerance and integration results are numerical, with bench confirmation pending.')
    (o/'headline.json').write_text(json.dumps(h,indent=2,allow_nan=False),encoding='utf-8')
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--params',type=Path,default=HOME/'routed.json');parser.add_argument('--out',type=Path,default=HOME/'results')
    a=parser.parse_args();export(a.out,json.loads(a.params.read_text(encoding="utf-8-sig")))
