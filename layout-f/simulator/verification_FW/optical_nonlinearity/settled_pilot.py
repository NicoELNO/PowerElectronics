"""Screen a fixed physical feedback sample on the routed converter's settled upper-reference load event."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np

from device_model import HERE, anchors, install, load_curves, sample, transient_population
from matched_load import SHA, element, ic
from reference_corner import install_reference
from routed_seeds import path_for, verify

sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from run import csvout, measures
sys.path.insert(0,str(HERE.parent/"disturbances"))
from analyze import settling


def simulate(binpath, folder, name):
    log=folder/(name+".log")
    flags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0)
    proc=subprocess.run([str(binpath),"-b","-o",log.name,name+".cir"],cwd=folder,
                        capture_output=True,creationflags=flags)
    msg=log.read_text(encoding="latin1")
    if proc.returncode or re.search(r"aborted|fatal error|doAnalyses:.*timestep",msg,re.I):
        raise RuntimeError(msg[-1600:])
    return msg


def solve_feedback(deck, output, exe, target):
    """Solve the entire nonlinear feedback DC point at the bridge's saved mean command."""
    bias=deck[deck.index(".include reference.lib"):deck.index("* UC3825A fault memory")]
    first=bias[:bias.index("* Secondary-side precision DC trim")]
    last=bias[bias.index("Racc_trim servo"):]
    rp1,rp2=element(deck,"Racc_top"),element(deck,"Racc_bot")
    ref=element(deck,"Vacc_feed")
    rin=element(deck,"Racc_int")
    leak=element(deck,"Racc_leak") if re.search(r"^Racc_leak ",deck,re.M) else 0
    ratio=rin/(rin+leak) if leak else 0
    # When a stress seed explicitly includes the 1 GΩ integral-capacitor leakage,
    # retain it. The nominal 40 ms seed uses a lossless integrator.
    eq=f"({ref}+{ratio:.15g}*(v(servo)-{ref})+v(servo)/1e5)*{1+rp1/rp2:.15g}"
    head=("Native feedback DC equilibrium, target physical bridge command\nVreturn s0 0 0\n"
          f"Vacc_for_clamp accref s0 {ref:.14g}\n")
    setup=head+"Bss out s0 V="+eq+"\nVtrim servo s0 4\n"+first+last
    def run(tag,op):
        src=setup+f"\n.control\nset wr_singlescale\nset numdgt=14\n{op}\nwrdata {tag}.dat v(vcommand) v(servo) i(vledsense) v(fbref) v(fbk) v(out) v(xtl431.2,s0) v(xtl431.3,xtl431.4)\nquit\n.endc\n.end\n"
        (output/(tag+".cir")).write_text(src,encoding="latin1")
        simulate(exe,output,tag)
        return np.atleast_2d(np.loadtxt(output/(tag+".dat")))
    coarse=run("dc_bracket","dc Vtrim .05 11.95 .005")
    indexes=np.flatnonzero((coarse[:-1,1]-target)*(coarse[1:,1]-target)<=0)
    if len(indexes)!=1:raise ValueError((target,indexes))
    k=indexes[0]
    fine=run("dc_local",f"dc Vtrim {coarse[k,2]:.12g} {coarse[k+1,2]:.12g} .00001")
    servo=float(np.interp(target,fine[::-1,1],fine[::-1,2]))
    setup=setup.replace("Vtrim servo s0 4\n",f"Vtrim servo s0 {servo:.14g}\n")
    final=run("dc_equilibrium","op")[0]
    cmd,servo,led,fbref,fbk,out,c18,c19=map(float,final[1:])
    if abs(cmd-target)>2e-5:raise ValueError((target,cmd))
    # DC capacitors are open. Seed this specimen's internal TL431 states with the
    # DC solution instead of inheriting the older stress current used by the source.
    ref_file=output/"reference.lib";lib=ref_file.read_text(encoding="latin1")
    for name,val in (("C_C18",c18),("C_C19",c19)):
        lib,n=re.subn(r"^("+name+r"\s+\S+\s+\S+\s+\S+)(?:\s+ic=\S+)?[ \t]*$",
                      lambda m:m[1]+f" ic={val:.14g}",lib,flags=re.M|re.I)
        if n!=1:raise ValueError(f"Unknown TL431 state capacitor {name}")
    ref_file.write_text(lib,encoding="latin1")
    return dict(command_V=cmd,servo_V=servo,LED_A=led,fbref_V=fbref,cathode_V=fbk,J2_DC_V=out,
                TL431_C18_V=c18,TL431_C19_V=c19,
                negative_integrator_input_V=ref+ratio*(servo-ref),source_target_V=target)


def set_dc_initial_conditions(deck, specimen, op, parts):
    """Apply the solved DC voltages to energy-storing elements before the real switched run."""
    for ref in ("Cf1","Cf2","Copto",*[f"Ccmdadd{i+1}" for i in range(len(parts.get("VCOMMAND_series_to_AGND",[])))]):
        deck=re.sub(r"^("+ref+r"\s+\S+\s+\S+\s+\S+)[ \t]*$",lambda m:m[1]+" IC=0",deck,flags=re.M|re.I)
    for cap,volt in (("Cf1",op["fbref_V"]-op["cathode_V"]),("Cacc_int",op["negative_integrator_input_V"]-op["servo_V"]),
                     ("Cacc_pole",op["servo_V"]),("Cacc_sense",op["negative_integrator_input_V"]+op["servo_V"]/1e5),
                     ("Copto",specimen.dc(op["LED_A"])),("Cf2",op["command_V"]),("Cout",op["J2_DC_V"])):
        deck=ic(deck,cap,float(volt))
    for k in range(4):deck=ic(deck,"Cextra"+str(k),op["J2_DC_V"])
    deck=re.sub(r"^(Vpre source_pre s0 )\S+",lambda m:m[1]+f"{op['J2_DC_V']:.14g}",deck,flags=re.M)
    deck=re.sub(r"^\.ic v\(out\)=\S+ v\(ce\)=\S+",f".ic v(out)={op['J2_DC_V']:.14g} v(ce)={op['J2_DC_V']:.14g}",deck,flags=re.M)
    for k in range(len(parts.get("VCOMMAND_series_to_AGND",[]))):deck=ic(deck,"Ccmdadd"+str(k+1),op["command_V"])
    for k in range(len(parts.get("VOUT_series_to_FB_REF",[]))):deck=ic(deck,"Cffadd"+str(k+1),op["J2_DC_V"]-op["fbref_V"])
    if "secondary_OV_override" in parts:
        ref_v=(2.5+.5*(op["J2_DC_V"]/47000-8e-6))/(1+.5/47000)
        deck=ic(ic(ic(deck,"Covref",ref_v),"Covgd",-op["cathode_V"]),"Covds",op["cathode_V"])
    if "secondary_UV_override" in parts:
        # Native warm pilot state has comparator B high, cathode shunt open.
        led_drop=2*.025865*np.log1p(op["LED_A"]/1e-12)+2*op["LED_A"]+element(deck,"Vledshift")
        leda=op["cathode_V"]+led_drop
        gate=(op["J2_DC_V"]/1060+leda/100000)/(1/1060+1/100000)
        deck=ic(ic(ic(deck,"Cuvgs",gate-leda),"Cuvgd",gate-op["cathode_V"]),"Cuvds",-led_drop)
        uv=parts["secondary_UV_override"]
        if "reference_C_F" in uv:
            reference=element(deck,"Vacc_feed") if uv.get("reference")=="precision" else ref_v
            resistance=uv["reference_R_ohm"];insulation=uv.get("insulation_ohm",float("inf"))
            reference=(reference-resistance*uv.get("input_bias_A",0))/(1+resistance/insulation)
            deck=ic(deck,"Cuvref",reference)
    return deck


def run(a):
    calibration=json.loads(a.calibration.read_text(encoding="utf-8-sig"))
    parts=transient_population(calibration["nominal_components"],upper=a.corner=="upper_reference")
    rp1=calibration["selected_RP1_ohm"]
    ctr,pole=(.4,5000) if a.corner=="upper_reference" else (.9,16000)
    seeds=HERE.parent/"disturbances"/("upper_reference/cases" if a.corner=="upper_reference" else "nominal_load_cases")
    if getattr(a,"seed_dir",None):
        if not getattr(a,"params",None):raise ValueError("--seed-dir requires extracted --params")
        src=path_for(a.seed_dir,"upper_reference" if a.corner=="upper_reference" else "nominal_return",a.line)
    else:src=seeds/str(a.line)/"case.cir"
    native=src.parent;out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    exe=a.ngspice.resolve()
    for fn in ("spice.rc",".spiceinit"):shutil.copyfile(native/fn,out/fn)
    install_reference(native/"reference.lib",out/"reference.lib",upper=a.corner=="upper_reference")
    s=src.read_text(encoding="latin1")
    actual=verify(s,a.params) if getattr(a,"params",None) else SHA
    assert "Ccross15 j1protected" in s and actual in s and "20.00125m" in s
    specimen=sample(load_curves(),ctr,anchors()[ctr],a.temperature)
    deck=install(s,specimen,pole,parts)
    deck,n=re.subn(r"^(Racc_top out accp )\S+",lambda m:m[1]+f"{rp1:.2f}",deck,flags=re.M|re.I)
    assert n==1
    target=ic(s,"Cf2")
    op=solve_feedback(deck,out,exe,target)
    deck=set_dc_initial_conditions(deck,specimen,op,parts)
    start=a.warm_ms+.00125;restore=start+4;end=restore+a.after_ms
    deck=deck.replace("20.00125m",f"{start:.8g}m").replace("24.00125m",f"{restore:.8g}m")
    deck=deck[:deck.index("\n.tran ")]
    extra=".save v(fwovgate) v(fwovdrain) v(fwovref) v(fbk) v(fwcmdcap1)\n" if "secondary_OV_override" in parts else ""
    if "secondary_UV_override" in parts:extra+=".save v(fwuvgate) v(fwuvdrain) v(leda)\n"
    deck+="\n"+f".tran 100n {end:.8g}m {start-.7:.8g}m 55n uic"+"\n.save v(out) v(mem) v(guarded) i(vprobe) v(vcommand) v(servo) i(vledsense) v(ilim)\n"+extra+".control\nset numdgt=12\nrun\n"
    deck+="let last=time[length(time)-1]\nprint last\n"
    for metric,method,node,low,high in (
        ("before","avg","v(out)",start-.030,start),("pre0","avg","v(out)",start-.55,start-.45),
        ("pre1","avg","v(out)",start-.15,start-.05),("preref","avg","v(servo)",start-.15,start-.05),
        ("peak","max","v(out)",start,restore),("minimum_return","min","v(out)",restore,end),
        ("latch","max","v(mem)",start,end),("guard_max","max","v(guarded)",restore,end),
        ("current_peak","max","i(vprobe)",restore,end),("late","avg","v(out)",end-.1,end),
        ("opto_before","avg","i(vledsense)",start-.15,start-.05)):
        deck+=f"meas tran {metric} {method} {node} from={low:.8g}m to={high:.8g}m\n"
    if extra:
        limit=parts["secondary_OV_override"]["limit_ohm"]
        deck+=f"let ovsink_a=(v(fbk)-v(fwovdrain))/{limit:.12g}\n"
        for key,node,mode,lo,hi in (("ov_off_a","ovsink_a","avg",start-.15,start-.05),
                                    ("ov_event_peak_a","ovsink_a","max",start,end),
                                    ("ov_led_peak_a","i(vledsense)","max",start,end),
                                    ("memcap_min","v(fwcmdcap1)","min",start,end)):
            deck+=f"meas tran {key} {mode} {node} from={lo:.8g}m to={hi:.8g}m\n"
    signals="v(out) v(mem) v(guarded) i(vprobe) v(vcommand) v(servo) i(vledsense) v(ilim)"
    if extra:signals+=" v(fwovgate) ovsink_a v(fwcmdcap1)"
    if "secondary_UV_override" in parts:
        limit=parts["secondary_UV_override"]["limit_ohm"]
        deck+=f"let uvsink_a=(v(fwuvdrain)-v(fbk))/{limit:.12g}\n"
        deck+=f"meas tran uv_off_a avg uvsink_a from={start-.15:.8g}m to={start-.05:.8g}m\n"
        deck+=f"meas tran uv_peak_a max uvsink_a from={restore:.8g}m to={end:.8g}m\n"
        signals+=" v(fwuvgate) uvsink_a"
    deck+=f"linearize {signals}\nset wr_singlescale\nwrdata pilot.dat {signals}\nquit\n.endc\n.end\n"
    (out/"case.cir").write_text(deck,encoding="latin1")
    fingerprint=hashlib.sha256((out/"case.cir").read_bytes()+(out/"reference.lib").read_bytes()).hexdigest()
    (out/"conditions.json").write_text(json.dumps(dict(original_PCB=SHA,board_sha256=actual,line=a.line,corner=a.corner,RP1=rp1,
        fixed_room_CTR=ctr,optical_T=a.temperature,pole_Hz=pole,opening_ms=start,restore_ms=restore,
        end_ms=end,parts=parts,initial_DC=op),indent=2))
    if a.build_only:return
    receipt=out/"result.csv"
    if receipt.exists():
        with receipt.open() as fp:prior=next(csv.DictReader(fp))
        if prior.get("evidence_method"):
            sys.path.insert(0,str(HERE.parent/"revised_cases"))
            from warm_equivalence import verify_result
            verify_result(out,prior,actual)
            if float(prior["last"])<(end-1e-5)*.001:raise ValueError("Equivalent load response was truncated")
            print(f"Verified the equivalent {a.line} V {a.corner} load case",flush=True);return
        if prior.get("simulation_sha256")==fingerprint and float(prior.get("last",0))>=(end-1e-5)*.001:
            print(f"Reused complete {a.line} V {a.corner} load case",flush=True);return
    m=measures(simulate(exe,out,"case"));assert m["last"]>=(end-1e-5)*.001
    rise=1000*(m["peak"]-m["before"]);drift=1000*(m["pre1"]-m["pre0"])
    wave=np.loadtxt(out/"pilot.dat");recovery=settling(wave[:,0],wave[:,1],restore/1000)
    result=dict(**m,rise_mV=rise,drift_mV=drift,actual_minus_DC_mV=1000*(m["before"]-op["J2_DC_V"]),
                return_recovery_ms=recovery,restored_observation_ms=a.after_ms,minimum_dwell_us=100,
                board_sha256=actual,simulation_sha256=fingerprint,
                settled_release_start=abs(drift)<=1 and abs(m["before"]-op["J2_DC_V"])<=.005,
                rise_pass=rise<=360,peak_pass=m["peak"]<=12.36,latch_clear=m["latch"]<2.5)
    csvout(out/"result.csv",[result]);print(result,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--calibration",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--ngspice",type=Path,required=True);p.add_argument("--line",type=int,choices=[40,50,60],default=60)
    p.add_argument("--temperature",type=int,default=25);p.add_argument("--corner",choices=["upper_reference","nominal"],default="upper_reference")
    p.add_argument("--warm-ms",type=float,default=2);p.add_argument("--after-ms",type=float,default=2)
    p.add_argument("--build-only",action="store_true")
    p.add_argument("--seed-dir",type=Path);p.add_argument("--params",type=Path)
    run(p.parse_args())
