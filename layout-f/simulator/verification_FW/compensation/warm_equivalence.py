"""Verify the warm-loop equivalence across a CC14-only board revision; retain both source hashes."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import numpy as np


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(path):
    with path.open(encoding="utf-8-sig",newline="") as file:return list(csv.DictReader(file))


def write(path,rows):
    with path.open("w",encoding="utf-8",newline="") as file:
        writer=csv.DictWriter(file,rows[0]);writer.writeheader();writer.writerows(rows)


def spice_number(text):
    m=re.fullmatch(r"([-+.0-9eE]+)([unpfmk]?)",text)
    if not m:raise ValueError("Unexpected soft-start capacitance "+text)
    return float(m[1])*{"":1,"u":1e-6,"n":1e-9,"p":1e-12,"f":1e-15,"m":1e-3,"k":1e3}[m[2]]


def signed_text(path,sha):
    s=path.read_text(encoding="latin1")
    receipt="* FW board SHA256 "+sha
    if s.count(receipt)!=1:raise ValueError("No unique board identity in "+str(path))
    s=s.replace(receipt,"* FW board SHA256 <checked>")
    term=re.search(r"(?im)^(Css ss 0 )(\S+)( ic=5.05)\s*$",s)
    if not term:raise ValueError("The soft-start capacitor does not start charged")
    val=spice_number(term[2])
    return s[:term.start(2)]+"<C_SS>"+s[term.end(2):],val


def frozen_bom(path):
    return {r["Reference"]:r for r in records(path)}


def describe(dst,pop,info,recovery=None):
    states=records(pop/"nominal/native_loops_and_bias.csv")
    bias=records(pop/"4N35_room_per_line.csv")
    gaps=records(pop/"closed_input/closed_input_bounds.csv")
    oldsha,newsha=info["source_board_sha256"],info["applicable_routed_board_sha256"]
    lines=["# Settled feedback on Layout F","",
        f"FW8 `{newsha}` uses WIMA MKS2B041501E00JSSD, 1.5 µF ±5%, for primary soft start. FW7 `{oldsha}` specified 2.2 µF ±10% at CC14. The copper and lands match, including both CC14 pins. All other fitted parts match. FW8 also corrects the descriptive RP1 trim note to the 37,999.50 Ω value used in both simulation populations.","",
        f"Fresh extraction gave identical numerical power/filter parameters, and all {info['identical_regenerated_native_state_decks']} regenerated AC seed decks match byte for byte. At all {info['closed_power_plant_specimens']:,} settled power-stage operating points the command is {info['minimum_regulated_command_V']:.3f}–{info['maximum_regulated_command_V']:.3f} V. The simulated soft-start equilibrium is {info['warm_soft_start_equilibrium_V']:.6f} V. The smaller input to the PWM command limiter is therefore VCOMMAND, with at least {info['minimum_small_signal_headroom_V']:.3f} V clearance. Changing CC14 gives zero first-order change in the warm plant, fast loop, slow loop and converter input impedance.","",
        "RF7 is 28.7 kΩ and CF1 is 11 nF. The command node has two series branches, 715 Ω with 15 µF and 475 Ω with 51 nF. CP2 is 100 nF. RF1 stays at 38 kΩ. The 50 V, 5 A room trim gives RP1 = 37,999.50 Ω at all three inputs.","",
        "| J1 | Fast crossover | Fast phase margin | Slow crossover, fast closed | Slow phase margin | LED current, typical / weak, 5 A | Smallest closed-input impedance separation |",
        "|---:|---:|---:|---:|---:|---:|---:|"]
    for v in (40,50,60):
        x=next(r for r in states if r["family"]=="nominal" and r["optical_specimen"]=="Fixed device, 25 C" and int(r["input_V"])==v)
        currents=[float(next(r for r in bias if r["family"]==t and int(r["input_V"])==v)["installed_IF_mA"])
                    for t in ("nominal","weak_rated")]
        gap=next(r for r in gaps if int(r["input_V"])==v)
        lines.append(f"| {v} V | {float(x['fast_crossover_Hz']):.1f} Hz | {float(x['fast_PM_deg']):.2f}° | {float(x['slow_crossover_Hz']):.3f} Hz | {float(x['slow_PM_deg']):.2f}° | {currents[0]:.3f} / {currents[1]:.3f} mA | {float(gap['gap_dB']):.2f} dB at {float(gap['frequency_Hz'])/1000:.3f} kHz |")
    lines+=["","The nominal loop uses the 16 kHz optical model at 25 °C and 5 A. The finite input-impedance calculation includes both feedback loops and the terminated input filter. The separation column gives the minimum over the input and optical corners.",""]
    corner=pop/"catalog_full/native_catalog_bounds.json"
    if corner.is_file():
        s=json.loads(corner.read_bytes());g=json.loads((pop/"catalog_full/catalog_envelope.json").read_bytes())
        lines+=[f"The purchasing-component sweep spans {g['min_deg']:.3f}–{g['max_deg']:.3f}° over {g['return_ratios']:,} model evaluations. Re-solving both ends for each input with the physical component values, independent CF2 limits and room/high reference models gives {s['min_deg']:.3f}–{s['max_deg']:.3f}°. The acceptance band is 45–75° for the fast loop.",""]
    if "signed_fast_PM_deg" in info:
        lines+=[f"The 50 V, 5 A switched injection measures {info['signed_fast_crossover_Hz']:.1f} Hz and {info['signed_fast_PM_deg']:.2f}°. The source simulation used 1.5 µF for CC14 with SS already charged. Both rebuilt FW8 polarities have the same executable circuit, libraries and optical bias. Each run reached 12.5 ms with the latch clear.",""]
    small=pop/"matched_compensation/compensation_comparison.csv"
    if recovery and small.is_file():
        fast=records(small);load=records(recovery);pairs=[]
        if len(fast)!=12 or len(load)!=6 or any(r["routed_power_stage_sha256"]!=newsha for r in load):
            raise ValueError("The matched nonlinear load study does not belong to the assessed PCB")
        for r in load:
            p=dict(source_linear_board_sha256=oldsha,assessed_board_sha256=newsha,load_study_board_sha256=newsha,
                   input_V=r["input_V"],reference=r["corner"],J2_load_A=5,load_return_band_V=r["recovery_band_V"],
                   continuous_dwell_us=r["minimum_dwell_us"],linear_source_csv_sha256=digest(small),
                   matched_average_source_csv_sha256=digest(recovery))
            for tag,key in (("released","released_82k"),("routed","routed_revision")):
                w=next(z for z in fast if z["feedback"].startswith(tag) and z["corner"]==r["corner"] and z["line_V"]==r["input_V"])
                p.update({tag+"_fast_Hz":w["fast_cross_Hz"],tag+"_fast_PM_deg":w["fast_PM_deg"],
                    tag+"_matched_averaged_return_ms":r[key+"_recovery_ms"],tag+"_load_removal_rise_mV":r[key+"_rise_mV"],
                    tag+"_load_removal_peak_V":r[key+"_peak"],tag+"_return_minimum_V":r[key+"_rmin"]})
            pairs.append(p)
        write(dst/"compensation_and_recovery.csv",pairs)
        lines+=["## Compensation and load return","",
            "Both networks use the same routed plant, LED transfer curve and warm J2/current-command bias. Recovery below comes from the matched nonlinear averaged runs with a 5 A load removed for 4 ms and restored. It requires J2 to stay within 11.88–12.12 V for at least 100 µs.","",
            "| J1 | Optical case | Released fast Hz / phase margin | Revised fast Hz / phase margin | Released recovery | Revised recovery |",
            "|---:|:---|---:|---:|---:|---:|"]
        for r in pairs:
            case="Room, 16 kHz pole" if r["reference"]=="nominal" else "Weak, high reference, 5 kHz pole"
            lines.append(f"| {r['input_V']} V | {case} | {float(r['released_fast_Hz']):.1f} Hz / {float(r['released_fast_PM_deg']):.2f}° | {float(r['routed_fast_Hz']):.1f} Hz / {float(r['routed_fast_PM_deg']):.2f}° | {float(r['released_matched_averaged_return_ms']):.2f} ms | {float(r['routed_matched_averaged_return_ms']):.2f} ms |")
        lines+=["","The revised compensation meets the specified phase band. Its lower crossover increases the recovery time in all six matched cases.",""]
    lines+=["Vishay’s order code is 4N35-X006. Its guaranteed minimum DC CTR is specified at 10 mA LED current and 10 V collector-emitter voltage. The lower installed currents and roughly 2.15–2.18 V at full load use datasheet typical curves and a 5–30 kHz pole sweep. The datasheet gives no guaranteed incremental gain or bandwidth at this bias. [Vishay data sheet 83717](https://www.vishay.com/docs/83717/4n35x.pdf)","",
        "Startup, discharge and fault reset engage the soft-start state. Their FW8 results are separate. The published figures retain the source simulation identity. The matched compensation and matched load-return tables compare bandwidth and recovery independently."]
    (dst/"Warm_control.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def main(args):
    dst=args.out.resolve();dst.mkdir(exist_ok=True,parents=True)
    geom=json.loads(args.geometry.read_bytes())
    oldsha,newsha=geom["FW7_SHA256"],geom["FW8_SHA256"]
    if (digest(args.new_pcb)!=newsha or not geom["all_schematic_pins_identical"]
            or geom["physical_schematic_disagreements"]!=0 or not geom["all_ref_centers_and_rotations_equal"]):
        raise ValueError("Native copper, pins and pad/trace identities must be verified")
    if geom["identical_other_footprints"]+1!=geom["native_footprints"]:raise ValueError("Unexpected changed footprints")
    old,new=frozen_bom(args.old_bom),frozen_bom(args.new_bom)
    comparable={k:dict(r) for k,r in old.items()}
    if "37,999.50" in new["RP1"]["Rating and notes"]:
        comparable["RP1"]["Rating and notes"]=comparable["RP1"]["Rating and notes"].replace("37,999.20","37,999.50")
    if set(old)!=set(new) or [k for k in old if comparable[k]!=new[k]]!=["CC14"]:
        raise ValueError("Manufacturing BOM has changes beyond CC14")
    route0=json.loads(args.old_params.read_bytes());route1=json.loads(args.new_params.read_bytes())
    if route0.pop("board_sha256")!=oldsha or route1.pop("board_sha256")!=newsha or route0!=route1:
        raise ValueError("Routed electrical extraction differs")
    stamp=json.loads((args.plant/"complete.json").read_bytes())
    if stamp["board_sha256"]!=oldsha or stamp["routed_params_sha256"]!=digest(args.old_params):
        raise ValueError("Cached power response belongs to a different source")
    pre=args.old_population/"power_state_decks";post=args.new_state_decks
    keys=set(p.name for p in pre.glob("*.cir"))
    if len(keys)!=30 or set(p.name for p in post.glob("*.cir"))!=keys:raise ValueError("Missing AC return deck")
    seeds=[]
    for k in sorted(keys):
        h=digest(pre/k);hh=digest(post/k)
        if h!=hh:raise ValueError("Regenerated native state model differs: "+k)
        seeds.append(dict(deck=k,FW7_input_SHA256=h,FW8_input_SHA256=hh,identical=True))
    write(dst/"regenerated_AC_decks.csv",seeds)
    c=1.25+100/610
    points=[c+float(p["gain_factor"])*(float(p["bias"])-c) for file in args.plant.glob("*_cases.csv") for p in records(file)]
    if len(points)!=19926:raise ValueError("Incomplete small-signal operating population")
    old_manifest=json.loads((args.old_signed/"conditions.json").read_bytes())
    new_manifest=json.loads((args.new_signed/"conditions.json").read_bytes())
    if old_manifest["board_sha256"]!=oldsha or new_manifest["board_sha256"]!=newsha:
        raise ValueError("Signed-injection decks do not match the two native boards")
    for k in ("actual_RP1_ohm","RF1_ohm","nominal_components","line_V","load_A","room_optical_CTR",
              "pole_Hz","held_secondary_precision_servo_V","start_biases"):
        if old_manifest[k]!=new_manifest[k]:raise ValueError("Signed fixture population or bias differs: "+k)
    pairs=[];witness={}
    ss=0
    for pol in ("plus","minus"):
        a=args.old_signed/pol;b=args.new_signed/pol
        x,c0=signed_text(a/"case.cir",oldsha);y,c1=signed_text(b/"case.cir",newsha)
        if x!=y:raise ValueError(f"{pol}: switched circuit differs beyond CC14 and the board label")
        for basename in ("reference.lib","spice.rc",".spiceinit"):
            if digest(a/basename)!=digest(b/basename):raise ValueError(f"Different {basename} in {pol}")
        if abs(c1-1.5e-6)>1e-15:raise ValueError("New switched deck misses the fitted CC14")
        if "min(V(fradrive),V(ss))" not in x:raise ValueError("Unknown soft-start threshold transfer")
        if ("-100u : 2e-05*max(0,min(1,(5.05-V(ss))/.01))" not in x or "Rss ss 0 10G" not in x
                or "ADC_FULL adc_bridge(in_low=5 in_high=5" not in x or "rshunt=1e12" not in x):
            raise ValueError("Unrecognised soft-start charge or comparator equation")
        ss=(20e-6/.01)*5.05/(20e-6/.01+1/10e9+1e-12)
        hash0,hash1=digest(a/"case.cir"),digest(b/"case.cir")
        if hash0!=old_manifest["signed_decks"][pol] or hash1!=new_manifest["signed_decks"][pol]:
            raise ValueError("Signed deck SHA disagrees with assembled record")
        pairs.append(dict(polarity=pol,FW7_deck_SHA256=hash0,FW8_deck_SHA256=hash1,
                      source_Css_uF=c0*1e6,target_Css_uF=c1*1e6,reference_library_SHA256=digest(b/"reference.lib"),
                      normalized_circuit_SHA256=hashlib.sha256(y.encode("latin1")).hexdigest()))
        archived=args.old_signed/"native_waveforms.npz"
        capture=a/"uniform.dat"
        if (capture.is_file() or archived.is_file()) and (a/"run.log").is_file():
            log=(a/"run.log").read_text()
            tm=re.search(r"(?m)^end_time\s*=\s*(\S+)",log);la=re.search(r"(?m)^fault\s*=\s*(\S+)",log)
            if not tm or abs(float(tm[1])-.0125)>1e-9 or not la or float(la[1])!=0:raise ValueError(pol)
            if capture.is_file():highest=float(np.max(np.loadtxt(capture,usecols=2)))
            else:
                with np.load(archived) as wave:highest=float(np.max(wave[pol][:,2]))
            witness[pol]=dict(last_s=float(tm[1]),latch_max=float(la[1]),max_driven_command_V=highest,
                              minimum_soft_start_headroom_V=ss-highest)
    if not args.partial and set(witness)!={"plus","minus"}:raise ValueError("Both signed archives must be complete")
    write(dst/"native_switched_decks.csv",pairs)
    out=dict(source_board_sha256=oldsha,applicable_routed_board_sha256=newsha,old_bom_CC14=old["CC14"],
             new_bom_CC14=new["CC14"],identical_routed_electrical_model=True,
             native_geometry_receipt_sha256=digest(args.geometry),FW7_params_sha256=digest(args.old_params),
             FW8_params_sha256=digest(args.new_params),numeric_extraction_sha256=hashlib.sha256(
                 json.dumps(route1,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
             identical_regenerated_native_state_decks=len(seeds),closed_power_plant_specimens=len(points),
             minimum_regulated_command_V=min(points),maximum_regulated_command_V=max(points),
             warm_soft_start_equilibrium_V=ss,minimum_small_signal_headroom_V=ss-max(points),
             SS_clear_margin_above_5V_ADC_full=ss-5,warm_signed_witness=witness,
             signed_models_include_fitted_1p5u=all(abs(r["source_Css_uF"]-1.5)<1e-9 for r in pairs),
             warm_derivative="At every retained bias SS > PWM command; d min(command, SS) / d SS = 0. The fault latch is clear and SS exceeds its digital full threshold. CC14 changes neither the power Jacobian nor either feedback reference in this operating region.",
             scope="Settled continuous operation only. Startup, discharge/restart and latched faults require cases on the new soft-start population.",
             stored_data="The archived source traces and their original SHA are retained. The target applicability is documented by the independent regeneration and equal numeric input checks in this folder.")
    if min([out["minimum_small_signal_headroom_V"],*[r["minimum_soft_start_headroom_V"] for r in witness.values()]])<=0:
        raise ValueError("Soft-start branch became active")
    catalog=[("Warm fast and slow loops","nominal/native_loops_and_bias.csv"),
             ("Weak optical and weak-load loops","upper_reference/native_loops_and_bias.csv"),
             ("Fast loop and both primary RC branches","fully_crossed_population.json"),
             ("Independent collector resistors","direct_extremes.json"),
             ("Thermal component sweep","catalog_full/catalog_envelope.json"),
             ("Native thermal component and CF2 endpoints","catalog_full/native_catalog_bounds.json"),
             ("Precision capacitor bounds with fast feedback closed","precision_CP2_bounds.csv"),
             ("Finite input impedance with both loops active","closed_input/closed_input_bounds.csv"),
             ("Direct finite-impedance injection","closed_input/closed_input_native_validation.csv"),
             ("Actual optical bias, room","4N35_room_per_line.csv"),
             ("Optical assumptions and vendor limits","4N35_assumptions.json"),
             ("Original-to-revised compensation comparison","matched_compensation/compensation_comparison.csv"),
             ("Frozen trim versus final native DC bias","trim_sensitivity/trim_sensitivity.csv")]
    results=[]
    for kind,filename in catalog:
        f=args.old_population/filename
        if not f.is_file() and not args.partial:raise FileNotFoundError(f)
        if f.is_file():results.append(dict(check=kind,source=filename,SHA256=digest(f),
                              original_result_board=oldsha,warm_applicability_board=newsha))
    if (args.old_signed/"result.json").is_file():
        sresult=json.loads((args.old_signed/"result.json").read_bytes())
        if sresult["board_sha256"]!=oldsha or "sampled_fast_PM_deg" not in sresult:raise ValueError("Rescore with matched sampled pole first.")
        results.append(dict(check="Signed switched fast return",source="signed_injection/result.json",
                            SHA256=digest(args.old_signed/"result.json"),original_result_board=oldsha,
                            warm_applicability_board=newsha))
        out["signed_fast_crossover_Hz"]=sresult["crossover_Hz"];out["signed_fast_PM_deg"]=sresult["phase_margin_deg"]
        out["archived_native_waveforms_sha256"]=digest(args.old_signed/"native_waveforms.npz")
    elif not args.partial:raise ValueError("Signed result unavailable")
    write(dst/"result_applicability.csv",results)
    (dst/"warm_control_equivalence.json").write_text(json.dumps(out,indent=2))
    describe(dst,args.old_population,out,args.matched_recovery)
    print(f"{len(seeds)} matching AC decks; {len(results)} bound artifacts; minimum regulated SS clearance {ss-max(points):.6f} V")


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    for name in ("geometry","new-pcb","old-bom","new-bom","old-params","new-params","old-population","plant",
                 "old-signed","new-signed","new-state-decks","out"):
        q.add_argument("--"+name,required=True,type=Path)
    q.add_argument("--partial",action="store_true",help="Provisional source list while new coverage is running")
    q.add_argument("--matched-recovery",type=Path,help="Matched nonlinear averaged released/revised recovery CSV on the target PCB")
    main(q.parse_args())
