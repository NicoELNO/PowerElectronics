"""Rebuild startup, line-step and LISN cases from a routed board and one frozen feedback population."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "simulation_FW"), str(HERE.parent / "optical_nonlinearity"), str(HERE.parent / "disturbances")]
from device_model import anchors, install, load_curves, sample, transient_population
from make_line import build as build_line
from matched_load import element, ic
from reference_corner import install_reference
from routing import value
from run import build, csvout, measures, read
from settled_pilot import set_dc_initial_conditions, simulate, solve_feedback


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_once(deck, pattern, replacement):
    result, count = re.subn(pattern, replacement, deck, flags=re.M | re.I)
    if count != 1:
        raise ValueError(f"Expected one occurrence, found {count} for {pattern}")
    return result


def freeze(deck, rp1):
    return replace_once(deck, r"^(Racc_top out accp )\S+", lambda m: m[1]+f"{rp1:.2f}")


def control(seed, dest, cal, exe, room=True, desired_command=None):
    reference = dest/"reference.lib"
    install_reference(reference,reference,upper=not room)
    if room and "room_reference_sha256" in cal and digest(reference)!=cal["room_reference_sha256"]:
        raise ValueError("The room TL431 library differs from the one used to select RP1")
    ctr, pole = (.9, 16000) if room else (.4, 5000)
    specimen = sample(load_curves(), ctr, anchors()[ctr], 25)
    parts = transient_population(cal["nominal_components"], upper=not room)
    deck = freeze(install(seed, specimen, pole, parts), cal["selected_RP1_ohm"])
    if desired_command is None:
        return deck, {}
    op = solve_feedback(deck, dest, exe, desired_command)
    return set_dc_initial_conditions(deck, specimen, op, parts), op


def regulated(srcdir, dest, params, volts):
    src = srcdir / f"power/two_loop_40ms/{volts}_guard/case.cir"
    seed = read(src)
    if "Dguardcatch" not in seed:
        seed = replace_once(seed, r"^Rj1guard connector",
            "Dguardcatch j1protected connector DESTR\n.model DESTR D(Is=12n N=1.6 Rs=.028 Cjo=110p Vj=.8 M=.5 Tt=20n BV=200 IBV=1m)\nRj1guard connector")
    build(src, seed, dict(params, manufacturer_guard_model="hot"), dest)
    deck = read(dest / "case.cir")
    if "Ccross15 j1protected" not in deck or "Rfw_manufacturer_core fw_lcon_pad1 j1protected" not in deck:
        raise ValueError("Check RAW connector and winding binding in regulated seed")
    return deck


def line(srcdir, dest, params, cal, exe):
    seed_dir = dest / "regulation_seed"
    raw = regulated(srcdir, seed_dir, params, 40)
    build_line(seed_dir / "case.cir", dest)
    seed = read(dest / "line.cir")
    result, op = control(seed, dest, cal, exe, desired_command=ic(raw, "Cf2"))
    return result, op, "line"


def detailed(srcdir, dest, params, cal, exe, volts, corner=None, power=False):
    # The archived LISN fixture resolves driver/MOSFET switching. The older
    # TL431-only controller in it is replaced by the complete matched pair.
    raw = regulated(srcdir, dest/"regulation_seed", params, volts)
    for lib in ("reference.lib", "spice.rc", ".spiceinit"):
        shutil.copyfile(dest/"regulation_seed"/lib, dest/lib)
    feedback, op = control(raw, dest, cal, exe, desired_command=ic(raw,"Cf2"))
    feedback = feedback[feedback.index(".include reference.lib"):feedback.index("* UC3825A fault memory")].strip()
    src = (srcdir / f"power/routed_load/{volts}_guard_diode/case.cir" if power else
           srcdir / f"system/final_rx_nominal_{volts}V_5nH/case.cir")
    used = dict(params, manufacturer_guard_model="hot")
    clk = 1.
    if corner:
        from worst_receiver import build_corner
        clk = build_corner(used,srcdir.parent,corner,dest)
    else:
        build(src, read(src), used, dest)
    fixture = read(dest/"case.cir")
    if corner:
        # At a detuned oscillator frequency two ideal PULSE breakpoints can
        # round to the same floating-point time. Use the same tiny phase
        # separation as the released stressed receiver (inside its blanking).
        fixture=replace_once(fixture,r"^(Vpol pol 0 PULSE\(0 1) 0 ",r"\1 0.37n ")
        fixture=replace_once(fixture,r"^(Vslot slot 0 PULSE\(0 \S+) 0 ",r"\1 0.18n ")
    first = fixture.index(".include TL431_compliance.lib")
    last = fixture.index(".include UCC27211_combined.lib", first)
    fixture = fixture[:first] + feedback + "\n\n" + fixture[last:]
    # Original explicit node guesses include the superseded LED string and
    # contradict the new feedback capacitor initial conditions.
    fixture = replace_once(fixture, r"^\.ic v\(vcommand\).*\n", "")
    if power:
        import runpy
        hook = runpy.run_path(str(HERE.parent/"power/probe.py"))["instrument"]
        fixture = hook(fixture,"power")
        # A Vaux source already measures the bridge gate-driver draw at J7.
        # The remaining current profiles belong to the group's system budget.
        fixture = fixture.replace("\n.control","\n.save i(vref5) v(ref5) v(aux) v(leda) v(out)\n.control",1)
        fixture = fixture.replace("quit\n.endc",
            "let ref5_w=-v(ref5)*i(vref5)\n"
            "let sec_feedback_w=v(out)*(v(out)-v(leda))/270\n"
            "meas tran controller_ref5_W avg ref5_w from=700u to=800u\n"
            "meas tran secondary_RF3_W avg sec_feedback_w from=700u to=800u\n"
            "meas tran servo_V_mean avg v(servo) from=700u to=800u\nquit\n.endc")
        fixture = fixture.replace("\n.save i(vref5)","\n.save v(servo) i(vref5)",1)
        capacitor_branches=[("C3","Resr","ce")]+[(f"bulk{i+1}",f"Rextra{i}",f"cextra{i}") for i in range(4)]
        probe_lines=[]
        for part,resistor,node in capacitor_branches:
            esr=element(fixture,resistor)
            probe_lines.extend([f"let cap_{part}_A=(v(out)-v({node}))/{esr:.12g}",
                                f"meas tran cap_{part}_rms_A rms cap_{part}_A from=700u to=800u"])
        fixture=fixture.replace("\n.control","\n.save "+" ".join(f"v({n})" for _,_,n in capacitor_branches)+"\n.control",1)
        fixture=fixture.replace("quit\n.endc","\n".join(probe_lines)+"\nquit\n.endc",1)
        return fixture, op, "case"
    fixture = replace_once(fixture, r"^(\.save i\(lpath1\).*)$", r"\1 v(vcommand) v(servo) i(vledsense)")
    fixture = fixture.replace("write receiver.raw ih i(lsource) v(bus) v(out) rcv_single",
        "set numdgt=12\nlet last=time[length(time)-1]\nprint last\n"
        f"meas tran rx_j2 avg v(out) from={.0006/clk:.12g} to={.0008/clk:.12g}\n"
        f"meas tran rx_servo avg v(servo) from={.0006/clk:.12g} to={.0008/clk:.12g}\n"
        f"meas tran rx_led avg i(vledsense) from={.0006/clk:.12g} to={.0008/clk:.12g}\n"
        "write receiver.raw ih i(lsource) v(bus) v(out) rcv_single")
    assert "write receiver.raw" in fixture and fixture.count("Xtl431 ") == 1
    return fixture, dict(op,clock_scale=clk,passive_corner=corner,
        ideal_clock_edge_offsets_ns=([.37,.18] if corner else [0,0])), "case"


def startup(srcdir, dest, params, cal, exe, volts, speed):
    src = srcdir / f"post_ready/{volts}_{speed}/case.cir"
    build(src, read(src), dict(params, manufacturer_guard_model="hot", precision_tolerance=True), dest)
    deck, _ = control(read(dest/"case.cir"), dest, cal, exe, room=False)
    # The historical hard IF changes the derivative discontinuously at zero
    # flux. The secondary UV branch exercises this DCM boundary on startup.
    # Taper the negative slope only within the last 1 mA of inductor state.
    deck = replace_once(deck,r"^Bflux 0 phi .*",
        "Bflux 0 phi I=(max(0,V(vl))+min(0,V(vl))*min(1,max(0,V(phi)/1m)))/10.8u")
    nodes = ["ss", "phi", "cu", "d", "bus", "out", "ce", "cextra0", "vcommand", "fbref",
             "fbcomp", "opto", "accp", "accn", "servo", "accref", "lx", "cf","xtl431.2","xtl431.3","xtl431.4"]
    parts = transient_population(cal["nominal_components"], upper=True)
    nodes += [f"fwcmdcap{i+1}" for i in range(len(parts.get("VCOMMAND_series_to_AGND",[])))]
    nodes += [f"fwffcap{i+1}" for i in range(len(parts.get("VOUT_series_to_FB_REF",[])))]
    if "secondary_OV_override" in parts:
        nodes += ["fwovref","fwovgate","fwovdrain","fwovbuf"]
        # A lossless transport line forces a sub-microsecond timestep for the
        # entire 0.915 s averaged ramp. Match its half-amplitude delay with
        # a single inertial pole in this envelope only. The switched windows
        # and load-removal simulations retain the full transport delay.
        delay = parts["secondary_OV_override"].get("propagation_s",.42e-6)
        deck = replace_once(deck,r"^Tovdelay .*\nRovterm .*\nBovbuf .*",
            f"Covdelay fwovtx s0 {delay/(1000*np.log(2)):.15g} IC=0\nBovbuf fwovbuf s0 V=V(fwovtx,s0)")
    if "secondary_UV_override" in parts:
        nodes += ["fwuvgate","fwuvdrain","leda","fwuvbuf"]
        if "reference_C_F" in parts["secondary_UV_override"]:
            nodes.append("fwuvref")
        delay = parts["secondary_UV_override"].get("propagation_s",.465e-6)
        deck = replace_once(deck,r"^Tuvdelay .*\nRuvterm .*\nBuvbuf .*",
            f"Cuvdelay fwuvtx s0 {delay/(1000*np.log(2)):.15g} IC=0\nBuvbuf fwuvbuf s0 V=V(fwuvtx,s0)")
    node_expr = " ".join(f"v({n})" for n in nodes)
    deck = deck.replace("\n.control","\n.save i(vj) "+node_expr+"\n.control",1)
    deck = deck.replace("set wr_singlescale", "set wr_singlescale\nlinearize "+node_expr+"\nwrdata envelope.dat "+node_expr)
    (dest/"channels.json").write_text(json.dumps(["time"]+nodes))
    return deck, {"initial_output_V":0,"initial_command_capacitors_V":0,"initial_softstart_V":1.410,
        "comparator_envelope":"first-order pole matched to the specified threshold delay" if "secondary_OV_override" in parts else None}, "case"


def switched_window(srcdir, dest, params, cal, exe, volts, speed, envelope, mode, lead_s=0.,worst_until_s=.914):
    src = srcdir / f"post_ready/window_{volts}_{speed}/case.cir"
    build(src, read(src), dict(params, manufacturer_guard_model="hot", precision_tolerance=True), dest)
    deck, _ = control(read(dest/"case.cir"), dest, cal, exe, room=False)
    channels = json.loads((envelope/"channels.json").read_text())
    raw = np.loadtxt(envelope/"envelope.dat")
    state = dict(zip(channels,raw.T))
    t = state["time"]
    if t[-1]<worst_until_s+.00099:
        raise ValueError("Incomplete averaged envelope")
    n = 5/14
    period = 5e-6
    lm = element(deck,"Lmag")
    phi = state["phi"]
    Linc = 10.8e-6/(1+.00282826*np.minimum(phi*phi,400))
    d = np.clip(state["d"],0,.96)
    on = np.maximum(0,(n*state["bus"]-state["out"]-.7)/Linc)
    half_ripple = .5*period*d*on
    half_mag = .5*period*d*state["bus"]/lm
    primary_peak = n*(state["cu"]+half_ripple)+half_mag
    if mode=="worst":
        i = int(np.argmax(np.where((t>.001)&(t<worst_until_s),primary_peak,-np.inf)))
    else:
        reference = .05776 if volts==40 and speed=="fast" else (.26178 if volts==40 else .74968)
        i = int(np.searchsorted(t,reference))
    target_i=i
    if lead_s:
        i=int(np.searchsorted(t,t[target_i]-lead_s-1e-12))
        lead_s=float(t[target_i]-t[i])
    def at(k):
        return float(state[k][i])
    # Start on a clock edge. Convert period-mean output current to valley
    # current, then invert the same cubic flux relation as the switched case.
    from scipy.optimize import brentq
    valley = max(0,at("cu")-half_ripple[i])
    phi0 = brentq(lambda p: p+.000942753290542676*p**3-valley,0,30)
    cap = {"Cflux":phi0,"Lmag":-half_mag[i],"Cout":at("ce"),"Cf1":at("fbref")-at("fbcomp"),
        "Cf2":at("vcommand"),"Copto":at("opto"),"Css":at("ss"),"Cacc_pole":at("servo"),
        "Cacc_int":at("accn")-at("servo"),"Cacc_sense":at("accp")}
    for k in range(4):
        cap["Cextra"+str(k)] = at("cextra0")
    parts = cal["nominal_components"]
    for k in range(len(parts.get("VCOMMAND_series_to_AGND",[]))):
        cap[f"Ccmdadd{k+1}"] = at(f"fwcmdcap{k+1}")
    for k in range(len(parts.get("VOUT_series_to_FB_REF",[]))):
        cap[f"Cffadd{k+1}"] = at(f"fwffcap{k+1}")-at("fbref")
    if "fwuvref" in state:
        cap["Cuvref"]=at("fwuvref")
    if "fwovref" in state:
        deck=replace_once(deck,r"^(Covgs \S+ \S+ \S+)[ \t]*$",r"\1 IC=0")
        cap.update(Covref=at("fwovref"),Covgs=at("fwovgate"),Covgd=at("fwovgate")-at("fwovdrain"),
                   Covds=at("fwovdrain"))
    if "fwuvgate" in state:
        cap.update(Cuvgs=at("fwuvgate")-at("leda"),Cuvgd=at("fwuvgate")-at("fwuvdrain"),
                   Cuvds=at("fwuvdrain")-at("leda"))
    for channel in ("ov","uv"):
        key=f"fw{channel}buf"
        if key in state:
            half=at(key)/2
            deck=replace_once(deck,rf"^(T{channel}delay .*?)\s*$",
                lambda m:m[1]+f" IC={half:.14g},{half/1000:.14g},{half:.14g},{-half/1000:.14g}")
    lib=dest/"reference.lib"
    text=lib.read_text(encoding="latin1")
    for node,voltage in (("C_C18",at("xtl431.2")),("C_C19",at("xtl431.3")-at("xtl431.4"))):
        text=replace_once(text,r"^("+node+r"\s+\S+\s+\S+\s+\S+)(?:\s+ic=\S+)?[ \t]*$",
            lambda m:m[1]+f" ic={voltage:.14g}")
    lib.write_text(text,encoding="latin1")
    for ref,voltage in cap.items():
        deck = ic(deck,ref,voltage)
    deck = replace_once(deck,r"^\.ic v\(out\)=\S+ v\(ce\)=\S+",
                        f".ic v(out)={at('out'):.14g} v(ce)={at('ce'):.14g}")
    span=.0008+lead_s
    points = np.linspace(0,span,int(np.ceil(span/.000025))+1)
    pwl = " ".join(f"{h:.9g} {v:.13g}" for h,v in zip(points,np.interp(t[i]+points,t,state["accref"])))
    deck = replace_once(deck,r"^Vaccnr accref s0 PWL\(.*\)$",f"Vaccnr accref s0 PWL({pwl})")
    if lead_s:
        deck=replace_once(deck,r"^\.tran 50n 800u 0 55n uic$",f".tran 50n {span:.14g} 0 55n uic")
        deck=deck.replace("from=100u to=800u",f"from={lead_s:.14g} to={span:.14g}")
        deck=deck.replace("from=0 to=800u",f"from=0 to={span:.14g}")
    return deck, {"envelope_time_s":float(t[i]),"mode":mode,"estimated_primary_peak_A":float(primary_peak[i]),
        "target_time_s":float(t[target_i]),"history_s":lead_s,"observation_end_s":span,
        "initial_output_V":at("out"),"initial_valley_A":float(valley),"initials":cap}, "case"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=["startup","window","line","power","receiver","limiting_receiver"])
    for flag in ["inputs","params","board","calibration","work","ngspice"]:
        parser.add_argument("--"+flag,type=Path,required=True)
    parser.add_argument("--lines",type=int,choices=[40,50,60],nargs="+",default=[40,50,60])
    parser.add_argument("--speeds",choices=["fast","slow"],nargs="+",default=["fast","slow"])
    parser.add_argument("--window-modes",choices=["original","worst"],nargs="+",default=["original","worst"])
    parser.add_argument("--history-us",type=float,default=0,help="Continuous switched history before the target aperture")
    parser.add_argument("--ramps",type=Path,help="Use completed averaged startup envelopes from this directory")
    parser.add_argument("--startup-assembly",type=Path,help="Board-specific SS capacitor and reference envelope settings")
    parser.add_argument("--worst-corners",type=Path,help="Passive-search limiting corners for this extracted network")
    parser.add_argument("--stage",action="store_true",help="Write decks and solve initial DC only")
    a = parser.parse_args()
    params = json.loads(a.params.read_text(encoding="utf-8-sig"))
    cal = json.loads(a.calibration.read_text(encoding="utf-8-sig"))
    if params["board_sha256"] != digest(a.board):
        raise ValueError("Extraction and physical board fingerprints differ")
    assembly=json.loads(a.startup_assembly.read_text()) if a.startup_assembly else None
    if assembly and assembly["pcb_sha256"]!=params["board_sha256"]:
        raise ValueError("SS population and board fingerprints differ")
    ramp_end=assembly["envelope_end_s"] if assembly else .915
    src = a.inputs.resolve()/"layout_e_bypass_selection"
    exe = a.ngspice.resolve()
    for v in ([40] if a.suite=="line" else a.lines):
        for speed in (a.speeds if a.suite in ("startup","window") else [""]):
            for mode in (a.window_modes if a.suite=="window" else [""]):
                tag = "_".join(str(x) for x in (v,speed,mode) if x)
                dest = a.work.resolve()/a.suite/tag
                dest.mkdir(parents=True,exist_ok=True)
                previous = dest/"conditions.json"
                prior = json.loads(previous.read_text()) if previous.is_file() else {}
                args = src,dest,params,cal,exe
                if a.suite=="line":
                    deck, details, name = line(*args)
                elif a.suite=="limiting_receiver":
                    if not a.worst_corners:
                        raise ValueError("A limiting-receiver run requires the independently searched passive corners")
                    corners = json.loads(a.worst_corners.read_text(encoding="utf-8-sig"))
                    corner, = (c for c in corners if c["V"]==v)
                    deck, details, name = detailed(*args,v,corner)
                elif a.suite=="receiver":
                    deck, details, name = detailed(*args,v)
                elif a.suite=="power":
                    deck, details, name = detailed(*args,v,power=True)
                elif a.suite=="startup":
                    deck, details, name = startup(*args,v,speed)
                else:
                    ramps=a.ramps.resolve() if a.ramps else a.work.resolve()/"startup"
                    ramp=ramps/f"{v}_{speed}"
                    cfg=json.loads((ramp/"conditions.json").read_text())
                    if (cfg["parent_or_routed_board"]!=digest(a.board) or cfg["calibration_sha256"]!=digest(a.calibration)
                            or cfg["deck_sha256"]!=digest(ramp/"case.cir")
                            or cfg["initialization"].get("assembly_sha256")!=(digest(a.startup_assembly) if assembly else None)):
                        raise ValueError(f"{ramp} did not use this routed board and soft-start population")
                    history=a.history_us*1e-6
                    if assembly and (v,speed,mode)==(40,"fast","original") and not history:
                        # The archived 57.76 ms aperture falls on the TL431's
                        # low-VKA transition. Initialize at 49.76 ms and run
                        # the physical switched circuit continuously through
                        # the requested aperture, with the latch live.
                        history=.008
                    deck, details, name = switched_window(*args,v,speed,ramp,mode,history,ramp_end-.001)
                    details.update(envelope_deck_sha256=cfg["deck_sha256"])
                if assembly and a.suite in ("window","startup"):
                    nominal=assembly["CC14_uF"][speed]
                    deck=replace_once(deck,r"^(Css ss 0 )\S+",lambda m:m[1]+f"{nominal:.12g}u")
                    details.update(SS_cap_uF=nominal,reference_cap_min_uF=assembly["CP3_min_uF"],ramp_end_s=ramp_end,
                        assembly_sha256=digest(a.startup_assembly))
                    if a.suite=="startup":
                        deck=replace_once(deck,r"^(Cnr nr s0 )\S+",lambda m:m[1]+f"{assembly['CP3_min_uF']:.12g}u")
                        deck=replace_once(deck,r"^(\.tran 20u )\S+",lambda m:m[1]+f"{ramp_end:.12g}")
                        deck,count=re.subn(r"from=0?\.909 to=0?\.915",f"from={ramp_end-.006:.12g} to={ramp_end:.12g}",deck)
                        if count!=3:raise ValueError("Expected three end-of-ramp measurements")
                    else:
                        deck=replace_once(deck,r"^meas tran event_fault MAX v\(mem\) (.*)$",
                            r"meas tran event_fault MAX v(mem) \1\nmeas tran entire_trip_margin MIN v(margin) \1\nmeas tran entire_choke_peak MAX i(vprobe) \1")
                path = dest/(name+".cir")
                path.write_text(deck,encoding="latin1")
                record = {"parent_or_routed_board":params["board_sha256"],"deck_sha256":digest(path),
                    "calibration_sha256":digest(a.calibration),"extracted_params_sha256":digest(a.params),
                    "reference_model_sha256":digest(dest/"reference.lib"),
                    "parts":cal["nominal_components"],"RP1_ohm":cal["selected_RP1_ohm"],
                    "input_V":v,"corner":speed,"suite":a.suite,"initialization":details}
                (dest/"conditions.json").write_text(json.dumps(record,indent=2))
                if a.stage:
                    continue
                stop = {"startup":("tlast",ramp_end),"window":("last",details.get("observation_end_s",.0008)),"line":("line_end",.030),
                        "power":("end_time",.0008),"receiver":("last",.0008),
                        "limiting_receiver":("last",.0008/details.get("clock_scale",1.))}[a.suite]
                receipt = dest/"metrics.json"
                if a.suite=="window" and record==prior and receipt.is_file():
                    if json.loads(receipt.read_text()).get(stop[0],0)>=stop[1]-1e-8:
                        print("Verified saved window",tag,flush=True)
                        continue
                m = measures(simulate(exe,dest,name))
                if m.get(stop[0],0)<stop[1]-1e-8:
                    raise ValueError(f"Incomplete case {dest}")
                (dest/"metrics.json").write_text(json.dumps(m,indent=2))
                if a.suite=="receiver":
                    sys.path.insert(0,str(a.inputs.resolve()/"layout_e_input_filter_study/emi"))
                    from measure import measure
                    from screen import F
                    spectrum=measure(dest,1.)
                    csvout(dest/"measured_bridge_harmonics.csv",[
                        dict(frequency_Hz=f,bridge_current_rms_A=i,board_sha256=params["board_sha256"],
                             deck_sha256=record["deck_sha256"]) for f,i in zip(F,spectrum["vr"][0])])
                print(a.suite,tag,m.get("peak",m.get("rx_j2",m.get("event_fault"))),flush=True)


if __name__=="__main__":
    main()
