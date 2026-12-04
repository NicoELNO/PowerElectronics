"""Replay the same 5 A release, four milliseconds open, and full-load return with a fixed 4N35 sample."""
from argparse import ArgumentParser
from pathlib import Path
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys

from scipy.optimize import brentq

from device_model import HERE, anchors, install, load_curves, sample, value
sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from run import csvout, measures

FITTED={"RF4_ohm":1000,"RF5_ohm":1000,"RF7_ohm":82000,"CF1_F":8.2e-9,"CF2_F":470e-12}
SHA="c641c32b68671b1446e3316c70263a86347bd5ae49520cbb8919dafe9c309da5"


def element(deck, reference):
    match=re.search(r"^"+reference+r"\s+\S+\s+\S+\s+(\S+)",deck,re.M|re.I)
    if not match:raise ValueError(reference)
    return value(match[1])


def ic(deck, ref, new=None):
    pat=r"^("+ref+r"\s+.*?\bic=)(\S+)"
    if new is None:return float(re.search(pat,deck,re.M|re.I)[2])
    deck,n=re.subn(pat,lambda m:m[1]+f"{new:.14g}",deck,flags=re.M|re.I)
    if n!=1:raise ValueError(ref)
    return deck


def cathode_drop(deck, current):
    # Loop from J2 to K, including the actual corner's LED voltage shift and LED shunt.
    vled=.025864*2*math.log1p(current/1e-12)+2*current
    extra=element(deck,"Vledshift") if re.search(r"^Vledshift ",deck,re.M|re.I) else 0
    vbranch=vled+extra
    return vbranch+(current+vbranch/element(deck,"Rledbias"))*element(deck,"Rf3")


def initialize(source, device, parts, pole):
    cmd=ic(source,"Cf2")
    old_opto=ic(source,"Copto")
    old_ctr=float(re.search(r"^Bopto0 .*?\*([0-9.]+)\s*$",source,re.M|re.I)[1])
    old_if=old_opto/old_ctr
    deck=install(source,device,pole,parts)
    target=(element(deck,"Vref5")-cmd)/element(deck,"Rf4")-cmd/element(deck,"Rcommand")
    target/=math.tanh(cmd/.15)
    new_if=brentq(lambda drive:device.dc(drive)-target,1e-7,.03)
    cf1_ic=ic(source,"Cf1")+cathode_drop(deck,new_if)-cathode_drop(source,old_if)
    deck=ic(ic(deck,"Cf1",cf1_ic),"Copto",target)
    return deck,dict(initial_command_V=cmd,initial_opto_A=target,estimated_initial_LED_A=new_if,
                     initial_CF1_V=cf1_ic,starting_fixture_CTR=old_ctr,starting_fixture_IF_A=old_if)


def assemble(source, device, parts, pole, title):
    deck,initial=initialize(source,device,parts,pole)
    assert re.search(r"Bstartclamp .*time<300u",deck) and "6.00125m" in deck
    deck=deck.replace(".control",".save i(vledsense) v(vcommand) v(fbk) v(s0) v(servo)\n.control")
    extra=["let led_mA=i(vledsense)*1000","let cathode_v=v(fbk)-v(s0)"]
    for label,vec in (("bias_J2","v(out)"),("bias_LED","led_mA"),("bias_command","v(vcommand)"),
                      ("bias_choke","i(vprobe)"),("bias_cathode","cathode_v"),("bias_servo","v(servo)")):
        for suffix,lo,hi in (("prior","1.6m","1.8m"),("final","1.8m","2m"),("recovered","8.8m","9m")):
            extra.append(f"meas tran {label}_{suffix} AVG {vec} from={lo} to={hi}")
    extra+=["meas tran min_led_mA MIN led_mA from=1.6m to=9m",
            "meas tran max_led_mA MAX led_mA from=1.6m to=9m"]
    deck=deck.replace("linearize v(out) v(mem)","\n".join(extra)+"\nlinearize v(out) v(mem)")
    deck=deck.replace(deck.splitlines()[0],title,1)
    return deck,initial


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--selection",type=Path,help="JSON containing the five RF4/RF5/RF7/CF1/CF2 engineering values")
    parser.add_argument("--calibration",type=Path,help="50 V nominal selection_result.json; applies its frozen RP1 to both cases")
    parser.add_argument("--line",type=int,choices=[40,50,60],default=50)
    parser.add_argument("--ctr",type=float,choices=[.4,.9,1.6],default=.9)
    parser.add_argument("--temperature",type=int,choices=[-55,-40,0,25,50,75,100],default=25)
    parser.add_argument("--pole",type=float,default=16000)
    parser.add_argument("--native",type=Path,default=HERE/"load_seeds",help="Directory with 40, 50 and 60 V routed native fixture directories")
    parser.add_argument("--out",type=Path,default=HERE/"matched_load")
    parser.add_argument("--design",choices=["original","candidate","both"],default="both")
    parser.add_argument("--build-only",action="store_true")
    parser.add_argument("--ngspice",default=os.getenv("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"))
    args=parser.parse_args()
    if args.design!="original" and not args.selection:parser.error("--selection is required for a corrective population")
    if not args.build_only and not args.ngspice:parser.error("Install ngspice 47 or set NGSPICE.")
    native=args.native/str(args.line)
    curves=load_curves()
    part=sample(curves,args.ctr,anchors()[args.ctr],args.temperature)
    root=args.out/f"{args.line}V_{args.ctr:g}CTR_{args.temperature}C_{args.pole:g}Hz"
    source=(native/"case.cir").read_text(encoding="latin1")
    params=json.loads((HERE.parents[1]/"simulation_FW/routed.json").read_text(encoding="utf-8-sig"))
    assert params["board_sha256"]==SHA and "Ccross15 j1protected" in source
    cases={"original":FITTED}
    if args.selection:cases["candidate"]=json.loads(args.selection.read_text(encoding="utf-8-sig"))
    summary=[]
    for design,parts in cases.items():
        if args.design!="both" and args.design!=design:continue
        prepared,initial=assemble(source,part,parts,args.pole,
            f"Group15/Layout FW {args.line}V/5A fixed 4N35 {args.ctr:g} ({args.temperature}C), {design}")
        if args.calibration:
            selected=json.loads(args.calibration.read_text(encoding="utf-8-sig"))["selected_RP1_ohm"]
            prepared,n=re.subn(r"^(Racc_top out accp )\S+",lambda m:m[1]+f"{selected:.2f}",prepared,flags=re.M|re.I)
            if n!=1:raise ValueError("Missing selected RP1")
        folder=root/design;folder.mkdir(parents=True,exist_ok=True)
        path=folder/"case.cir";path.write_text(prepared,encoding="latin1")
        for name in ("spice.rc",".spiceinit","reference.lib"):
            shutil.copyfile(native/name,folder/name)
        entry=dict(design=design,input_V=args.line,original_board_sha256=SHA,
                   seed_sha256=hashlib.sha256((native/"case.cir").read_bytes()).hexdigest(),
                   generated_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                   CTR_25C_anchor=args.ctr,IF_anchor_mA=part.anchor_A*1000,
                   optical_curve_temperature_C=args.temperature,optical_pole_Hz=args.pole,**parts,**initial)
        (folder/"inputs.json").write_text(json.dumps(entry,indent=2))
        if args.build_only:continue
        run=subprocess.run([args.ngspice,"-b","-o","run.log","case.cir"],cwd=folder,capture_output=True)
        log=(folder/"run.log").read_text(encoding="latin1");m=measures(log)
        if run.returncode or m.get("last",0)<.009001 or "aborted" in log.lower():
            raise RuntimeError(f"Truncated matched disturbance {folder}: {log[-750:]}")
        drift=1000*(m["bias_j2_final"]-m["bias_j2_prior"])
        entry.update(J2_before_V=m["j2before"],absolute_peak_V=m["peak_release"],
            rise_V=m["peak_release"]-m["j2before"],return_min_V=m["return_v_min"],
            final_mean_V=m["bias_j2_recovered"],pre_event_mean_drift_mV=drift,
            pre_event_IF_drift_uA=1000*(m["bias_led_final"]-m["bias_led_prior"]),
            pre_event_IL_drift_mA=1000*(m["bias_choke_final"]-m["bias_choke_prior"]),
            LED_min_mA=m["min_led_ma"],LED_max_mA=m["max_led_ma"],
            fault_max_V=m["event_fault"],end_s=m["last"])
        csvout(folder/"result.csv",[entry]);summary.append(entry)
    if summary:csvout(root/("comparison.csv" if args.design=="both" else f"{args.design}_results.csv"),summary)


if __name__=="__main__":main()
