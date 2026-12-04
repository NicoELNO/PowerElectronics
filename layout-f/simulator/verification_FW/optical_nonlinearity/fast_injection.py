"""Inject a matched signed multisine into the fast feedback path with precision trim fixed at its DC value."""
from argparse import ArgumentParser
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import re
import shutil

import numpy as np
from device_model import HERE, anchors, install, load_curves, sample
from matched_load import SHA, ic
from reference_corner import install_reference
from routed_seeds import path_for, verify
from settled_pilot import set_dc_initial_conditions, solve_feedback


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--calibration",type=Path,required=True,help="select_RP1.py selection_result.json")
    p.add_argument("--out",type=Path,default=HERE/"fast_only_switched")
    p.add_argument("--build-only",action="store_true")
    p.add_argument("--score-only",action="store_true")
    p.add_argument("--fast-reference",type=Path,help="Matched native 16 kHz nominal native_bode.csv")
    p.add_argument("--seed-dir",type=Path);p.add_argument("--params",type=Path)
    p.add_argument("--ngspice",default=os.getenv("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"))
    a=p.parse_args()
    spec=importlib.util.spec_from_file_location("signed_fra",HERE.parent/"switched_injection/replay.py")
    signed=importlib.util.module_from_spec(spec);spec.loader.exec_module(signed)
    signed.FREQUENCIES=np.array([400,600,800,1000,1200,1400,1600,1800,2000,2400,3000,3800,4600],float)
    calibration=json.loads(a.calibration.read_text(encoding="utf-8-sig"))
    assert calibration["line_V"]==50 and calibration["load_A"]==5 and calibration["original_board_sha256"]==SHA
    rp1=calibration["selected_RP1_ohm"];vservo=calibration["solved_servo_V"]
    options=calibration["nominal_components"]
    if not a.score_only:
        seed=path_for(a.seed_dir,"regulated",50) if a.seed_dir else HERE.parent/"optocoupler/seeds/50.cir"
        if a.seed_dir and not a.params:raise ValueError("--seed-dir requires extracted --params")
        base=seed.read_text(encoding="latin1");actual=verify(base,a.params) if a.params else SHA
        optical=sample(load_curves(),.9,anchors()[.9],25)
        populated=install(base,optical,16000,options)
        populated,count=re.subn(r"^(Racc_top out accp )\S+",lambda m:m[1]+f"{rp1:.2f}",populated,flags=re.M|re.I)
        assert count==1
        folder=a.out/"seed";folder.mkdir(parents=True,exist_ok=True)
        for name in ("spice.rc",".spiceinit"):
            shutil.copyfile(seed.parent/name,folder/name)
        install_reference(seed.parent/"reference.lib",folder/"reference.lib")
        initial=solve_feedback(populated,folder,Path(a.ngspice).resolve(),calibration["bridge_target_command_V"])
        populated=set_dc_initial_conditions(populated,optical,initial,options)
        populated,count=re.subn(r"^Baccout servo s0 .*",
            f"Vfixedprecision servo s0 {vservo:.14g}",populated,flags=re.M|re.I)
        assert count==1
        (folder/"case.cir").write_text(populated,encoding="latin1")
        signed.prepare(folder,a.out,1,expected_rp1=rp1)
        run_info=dict(original_board_sha256=SHA,board_sha256=actual,nominal_components=options,
            actual_RP1_ohm=rp1,RF1_ohm=38000.,held_secondary_precision_servo_V=vservo,
            line_V=50,load_A=5,room_optical_CTR=.9,pole_Hz=16000,hardware_temperature_C=27,
            start_biases=initial,seed_sha256=hashlib.sha256((folder/"case.cir").read_bytes()).hexdigest(),
            signed_decks={pol:hashlib.sha256((a.out/pol/"case.cir").read_bytes()).hexdigest()
                          for pol in ("plus","minus")},
            injection="3 mVpk per tone; return=-V(vcommand)/V(fradrive) using complex signed half-difference",
            loop_scope="precision servo replaced with independently solved DC voltage; Racc_trim and divider retained")
        (a.out/"conditions.json").write_text(json.dumps(run_info,indent=2))
        if a.build_only:return
        if not a.ngspice:p.error("Use --ngspice or set NGSPICE.")
        for pol in ("plus","minus"):signed.simulate(a.out/pol,str(Path(a.ngspice).resolve()))
    stamp=json.loads((a.out/"conditions.json").read_text())
    if stamp["nominal_components"]!=options or stamp["actual_RP1_ohm"]!=rp1:
        raise ValueError("The switched waveforms used a different populated design.")
    if a.params and stamp["board_sha256"]!=json.loads(a.params.read_text(encoding="utf-8-sig"))["board_sha256"]:
        raise ValueError("The switched data and requested extracted geometry are different.")
    measured_sha=stamp["board_sha256"];certificate=None
    borrowed=a.score_only and not (a.out/"plus/run.log").exists() and (a.out/"measured_FW7/conditions.json").is_file()
    if borrowed:
        certificate=a.out/"warm_control_equivalence.json";proof=json.loads(certificate.read_bytes())
        measured_sha=proof["source_board_sha256"]
        source=json.loads((a.out/"measured_FW7/conditions.json").read_bytes())
        if (proof["applicable_routed_board_sha256"]!=stamp["board_sha256"] or source["board_sha256"]!=measured_sha
                or set(proof["warm_signed_witness"])!={"plus","minus"} or not proof["signed_models_include_fitted_1p5u"]
                or source["start_biases"]!=stamp["start_biases"]):
            raise ValueError("Archived switched measurements do not bind to this assembled revision")
        if hashlib.sha256((a.out/"native_waveforms.npz").read_bytes()).hexdigest()!=proof["archived_native_waveforms_sha256"]:
            raise ValueError("Archived native waveforms differ from the measured source")
    for pol,digest in stamp["signed_decks"].items():
        tile=a.out/pol
        if hashlib.sha256((tile/"case.cir").read_bytes()).hexdigest()!=digest:
            raise ValueError(f"{pol} circuit changed since generation")
        measured=a.out/"measured_FW7"/pol if borrowed else tile
        if borrowed:
            src=(measured/"case.cir").read_bytes();dst=(tile/"case.cir").read_bytes()
            if (hashlib.sha256(src).hexdigest()!=source["signed_decks"][pol]
                or src.replace(measured_sha.encode(),b"board")!=dst.replace(stamp["board_sha256"].encode(),b"board")
                or any((measured/f).read_bytes()!=(tile/f).read_bytes() for f in ("reference.lib","spice.rc",".spiceinit"))):
                raise ValueError("The measured and assessed signed decks differ electrically")
        log=(measured/"run.log").read_text(errors="replace")
        done=re.search(r"(?m)^end_time\s*=\s*(\S+)",log)
        fault=re.search(r"(?m)^fault\s*=\s*(\S+)",log)
        if not done or abs(float(done[1])-signed.WINDOW_END)>1e-8 or not fault or float(fault[1])>=1:
            raise ValueError(f"Incomplete or latched {pol} record")
    title=f"Layout F · {stamp['board_sha256'][:12]} · 50 V, 5 A\nFast loop, fixed precision trim · room 4N35 · 16 kHz optical pole"
    if borrowed:title+=f"\nSigned data on {measured_sha[:12]} · verified identical executable circuit"
    signed.measured(a.out,1,None,title=title,fast_reference=a.fast_reference)
    metrics=json.loads((a.out/"result.json").read_text())
    metrics["fast_PM_45_to_75_deg"]=bool(45<=metrics["phase_margin_deg"]<=75)
    metrics["original_board_sha256"]=SHA
    metrics["board_sha256"]=stamp["board_sha256"]
    if borrowed:
        metrics.update(measured_source_board_sha256=measured_sha,assessed_board_sha256=stamp["board_sha256"],
                       warm_equivalence_sha256=hashlib.sha256(certificate.read_bytes()).hexdigest())
    (a.out/"result.json").write_text(json.dumps(metrics,indent=2))


if __name__=="__main__":main()
