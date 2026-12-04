"""Read-only measurements on FW production simulations; ngspice output uses eng_ prefixes."""
def instrument(deck, group):
    if group not in ('regulated','power','overload'):
        return deck
    saves=set()
    expressions=[]
    measures=[]
    def measure(name, mode, vec, interval):
        measures.append(f'meas tran eng_{name} {mode} {vec} {interval}')
    def expr(name, formula):
        expressions.append(f'let ep_{name}={formula}')
        return 'ep_'+name
    if group in ('power','regulated'):
        fast=group=='power'
        start, stop, unit=(700,800,'u') if fast else (39.9,40.,'m')
        interval=f'from={start:g}{unit} to={stop:g}{unit}'
        saves.update('v(p) v(b) i(lmag) i(lleak) i(vd1) i(vd2) v(x) v(da1) v(da2) v(terminal) i(vinput) v(out)'.split())
        if 'fw_lcon_pad1' in deck:
            saves.update(['v(fw_lcon_pad1)','v(j1protected)'])
            measure('lcon_winding_vrms','rms',expr('lconvolts','v(fw_lcon_pad1)-v(j1protected)'),interval)
        for key in ['i(lmag)','i(lleak)','i(vd1)','i(vd2)']:
            base={'i(lmag)':'imag','i(lleak)':'ipri','i(vd1)':'isec1','i(vd2)':'isec2'}[key]
            for metric in ('min','max','rms','avg'):
                measure(base+'_'+metric,metric,key,interval)
        measure('j1_source_w','avg',expr('j1w','-v(terminal)*i(vinput)'),interval)
        # Connector transducer sits after the external cable. Its current includes all three film branches.
        saves.update(['v(connector)','i(lsource)'])
        measure('connector_w','avg',expr('j1boardw','v(connector)*i(lsource)'),interval)
        measure('output_w','avg',expr('j2w','5*v(out)'),interval)
        expr('vp','v(p)-v(b)')
        expr('vpp','(ep_vp+abs(ep_vp))/2')
        expr('vpn','(ep_vp-abs(ep_vp))/2')
        for k in ('vp','vpp','vpn'):
            measure(k+'_vs','integ','ep_'+k,interval)
        for k in (1,2):
            reverse=expr(f'd{k}rev',f'v(x)-v(da{k})')
            loss=expr(f'd{k}loss',f'-ep_d{k}rev*i(vd{k})')
            measure(f'd{k}_peak_reverse_v','max',reverse,interval)
            measure(f'd{k}_loss_w','avg',loss,interval)
        if fast:
            saves.add('i(vaux)')
            measure('bridge_gate_driver_J7_w','avg',expr('driverw','-13*i(vaux)'),interval)
            for k in range(1,5):
                saves.update([f'v(q{k}d)',f'v(sc{k})',f'v(ftg{k})',f'i(ldp{k})',f'i(lgp{k})'])
                lead=expr(f'q{k}lead',f'v(q{k}d)-v(sc{k})')
                die=expr(f'q{k}die',f'v(ftd{k})-v(fts{k})')
                watt=expr(f'q{k}loss',f'ep_q{k}die*i(ldp{k})+(v(ftg{k})-v(fts{k}))*i(lgp{k})')
                measure(f'q{k}_physical_lead_v','max',lead,interval)
                measure(f'q{k}_die_v','max',die,interval)
                measure(f'q{k}_die_w','avg',watt,interval)
                measure(f'q{k}_rms_a','rms',f'i(ldp{k})',interval)
        else:
            saves.update('v(phi) v(cmd) v(ramp) v(amp) v(ret) v(margin) v(ilim) i(vprobe)'.split())
            for key,vec in [('choke_current','i(vprobe)'),('flux_state','v(phi)'),('shunt_v','v(ret)'),('sense_v','v(amp)'),('ramp_v','v(ramp)'),('cmd_v','v(cmd)'),('triphead_v','v(margin)'),('ilim_v','v(ilim)')]:
                for op in ('min','max'):measure(key+'_'+op,op,vec,interval)
            measure('choke_rms','rms','i(vprobe)',interval)
            for i in range(10):
                period=f'from={39.9+i*.01:.5f}m to={39.91+i*.01:.5f}m'
                for k in ('vpp','vpn'):measure(f'cycle{i}_{k}_vs','integ','ep_'+k,period)
    else:
        saves.update('v(phi) v(ret) v(ramp) v(shuntamps) i(vprobe) v(margin) v(ilim) v(cmd)'.split())
        interval='from=5m to=$&last'
        for key,vec,op in [('peak_output_current','i(vprobe)','max'),('peak_flux_state','v(phi)','max'),('peak_shunt_a','v(shuntamps)','max'),('peak_shunt_v','v(ret)','max'),('peak_ilim','v(ilim)','max'),('guard_min','v(margin)','min'),('max_ramp','v(ramp)','max')]:
            measure(key,op,vec,interval)
    assert deck.count('.control')==1 and deck.count('quit\n.endc')==1
    deck=deck.replace('.control','.save '+' '.join(sorted(saves))+'\n.control',1)
    return deck.replace('quit\n.endc','\n'.join(expressions+measures)+'\nquit\n.endc',1)
