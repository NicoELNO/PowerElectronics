"""WE-HCF 74436410150 model, with the PCB outside the two winding terminals."""
import math
import re

NOMINAL_UH = 1.5
L_LIMITS_UH = (1.275, 1.725)
SRF_MHZ = 43.24
NOMINAL_PF = 1e12 / ((2 * math.pi * SRF_MHZ * 1e6)**2 * NOMINAL_UH * 1e-6)
C_LIMITS_PF = (NOMINAL_PF / 2, NOMINAL_PF * 2)


def interpolate_corner(source, old, new):
    a, b, c = old
    x, y, z = new
    if source < b:
        return x + (y - x) * max(0, (source - a) / (b - a))
    return y + (z - y) * min(1, (source - b) / (c - b))


def network(lines, params, value):
    """Keep the original current-probe names and initial operating point."""
    for rname, lname, cname in (("Rfront","Lfront","Cfront"), ("Rj1guard","Lj1guard","Cj1guard"),
                                 ("Rguard","Lguard","Cguard")):
        components = {key: next((s.split() for s in lines if s.lower().startswith(key.lower()+" ")), None)
                      for key in (rname,lname,cname)}
        r, l, c = components.values()
        if not (r and l and c):
            continue
        if r[2] == l[1]:
            upstream, downstream = r[1], l[2]
        elif l[2] == r[1]:
            upstream, downstream = l[1], r[2]
        else:
            raise ValueError(f"Unknown connector choke endpoints {r} {l}")
        winding_uH = value(l[3]) * 1e6
        winding_pF = value(c[3]) * 1e12
        # Archived fixtures identify their corners using the previous Coilcraft scale.
        # Search-generated FW fixtures already contain actual Wurth values.
        if not params.get("guard_exact", False):
            winding_uH = interpolate_corner(winding_uH, (1.2,1.5,1.8), (L_LIMITS_UH[0],NOMINAL_UH,L_LIMITS_UH[1]))
            winding_pF = interpolate_corner(winding_pF, (8,15.5,30), (C_LIMITS_PF[0],NOMINAL_PF,C_LIMITS_PF[1]))
        hot_winding = params["guard_component"]["R_winding_125C_mohm"] * .001
        other = params["guard_mohm"] * .001 - hot_winding
        model = params.get("manufacturer_guard_model")
        winding_resistance=hot_winding
        if model:
            if not params.get("guard_exact"):
                winding_uH,winding_pF=1.486,9.173
            winding_resistance=hot_winding if model=="hot" else .00133
        if other <= 0:
            raise ValueError("Nonpositive connector-route and joint resistance")
        # The winding C spans the component pads; it bypasses only the internal
        # L and DCR. PCB L, copper and joint resistance remain outside this branch.
        added = [
            f"{rname} {upstream} fw_lcon_route {other:.14g}",
            f"Lfwroute fw_lcon_route fw_lcon_pad1 {params['connector_loop_nh']*1e-9:.14g} " + " ".join(l[4:]),
            f"Rfw_winding fw_lcon_pad1 fw_lcon_core {winding_resistance:.14g}",
            f"{lname} fw_lcon_core {downstream} {winding_uH*1e-6:.14g} " + " ".join(l[4:]),
            f"{cname} fw_lcon_pad1 {downstream} {winding_pF*1e-12:.14g} " + " ".join(c[4:]),
        ]
        if model:
            added.append(f"Rfw_manufacturer_core fw_lcon_pad1 {downstream} 1082")
        omit = {rname.lower(),lname.lower(),cname.lower()}
        lines[:] = [s for s in lines if not s.strip() or s.split()[0].lower() not in omit]
        lines[1:1] = added
        return upstream, downstream, winding_uH, winding_pF
    return None


def winding_measurements(deck, params):
    """Cold connection uses the actual WE terminals and de-embeds the LFIL route."""
    matched = re.search(r"^Lfilter (\S+) (\S+) (\S+)", deck, re.M | re.I)
    if not matched:
        return deck
    from routing import value
    a, x = matched[1], matched[2]
    r = re.search(r"^Rfilter (\S+) (\S+) (\S+)", deck, re.M | re.I)
    if not r or x != r[1]:
        raise ValueError("Unknown LFIL endpoints")
    total_l = value(matched[3])
    total_r = value(r[3])
    nominal_winding_R = .00890 * (1 + .00393 * (125 - 25))
    # Lfilter and Rfilter carry the same series current in this short cold-plug fixture.
    code = (f"let v_lcon=v(fw_lcon_pad1)-v(raw)\n"
            f"let v_lfil={(total_l-params['filter_loop_nh']*1e-9)/total_l:.15g}*(v({a})-v({x}))"
            f"+{nominal_winding_R/total_r:.15g}*(v({x})-v({r[2]}))\n"
            "meas tran lcon_max max v_lcon\nmeas tran lcon_min min v_lcon\n"
            "meas tran lfil_max max v_lfil\nmeas tran lfil_min min v_lfil\n"
            "let high60=(abs(v_lcon)>60)\nlet high250=(abs(v_lcon)>250)\n"
            "meas tran above60_s integ high60\nmeas tran above250_s integ high250\n"
            "meas tran diode_max max i(Lcatch_pcb)\nmeas tran diode_min min i(Lcatch_pcb)\n"
            "meas tran bus_max max v(bus)\nmeas tran bus_min min v(bus)\n"
            "meas tran min_conn min v(conn)\nmeas tran min_jcurr min source\n")
    return deck.replace("quit\n.endc",code+"quit\n.endc")
