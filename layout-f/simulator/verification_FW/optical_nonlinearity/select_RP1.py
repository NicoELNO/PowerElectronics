"""Select one room-temperature RP1 using the nominal physical optical sample and 50 V/5 A plant target."""
from argparse import ArgumentParser
from pathlib import Path
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess

import numpy as np
from device_model import HERE, anchors, install, load_curves, sample
from matched_load import FITTED, SHA, ic
from reference_corner import install_reference
from routed_seeds import path_for, verify


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--selection",type=Path)
    p.add_argument("--seed-dir",type=Path)
    p.add_argument("--params",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--ngspice",default=os.getenv("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"))
    a=p.parse_args()
    parts=json.loads(a.selection.read_text(encoding="utf-8-sig")) if a.selection else FITTED
    with (HERE.parent/"optocoupler/operating_points.csv").open() as fp:
        target=next(float(r["VCE_V"]) for r in csv.DictReader(fp)
                    if float(r["input_V"])==50 and float(r["load_A"])==5 and float(r["DC_CTR_assumption"])==.9)
    source=(path_for(a.seed_dir,"regulated",50) if a.seed_dir else HERE.parent/"optocoupler/seeds/50.cir")
    native=source.parent
    seed=source.read_text(encoding="latin1")
    if a.seed_dir and not a.params:p.error("The routed input requires its matching --params file")
    board=verify(seed,a.params) if a.params else SHA
    if a.seed_dir:target=ic(seed,"Cf2")
    core=seed[seed.index(".include reference.lib"):seed.index("* UC3825A fault memory")]
    assert "Rf1 divtop fbref 38000" in core
    # DC trim on the populated board sets the slow-servo output required by this
    # actual fast-loop DC loading. Sweep that single unknown at fixed, rated J2.
    core=core[:core.index("* Secondary-side precision DC trim")]+core[core.index("Racc_trim servo"):]
    device=sample(load_curves(),.9,anchors()[.9],25)
    circuit=install(core,device,16000,parts)
    prologue=("Layout FW 50 V, 5 A, room temperature: select RP1 once\n"
             "VJ2 out s0 12\nVreturn s0 0 0\nVacc_for_clamp accref s0 2.5\nVtestservo servo s0 4\n")
    write=".control\nset wr_singlescale\nset numdgt=14\n"
    dest=a.out;dest.mkdir(parents=True,exist_ok=True)
    for name in ("spice.rc",".spiceinit"):
        shutil.copyfile(native/name,dest/name)
    install_reference(native/"reference.lib",dest/"reference.lib")
    for passname,command,readback in (("bias_scan","dc Vtestservo .05 11.95 .005","scan"),
                                      ("fine_scan","","fine"),("at_selected_servo","op","selected")):
        if passname=="fine_scan":
            command=f"dc Vtestservo {pair[0,2]:.12g} {pair[1,2]:.12g} .000025"
        if passname=="at_selected_servo":
            prologue=re.sub(r"Vtestservo servo s0 4",f"Vtestservo servo s0 {servo:.14g}",prologue)
        path=dest/f"{passname}.cir"
        path.write_text(prologue+circuit+write+command+"\nwrdata "+readback+
                        ".dat v(vcommand) v(servo) i(vledsense) v(fbk) v(fbref)\nquit\n.endc\n.end\n",encoding="latin1")
        res=subprocess.run([a.ngspice,"-b","-o",passname+".log",path.name],cwd=dest,capture_output=True)
        if not (dest/(readback+".dat")).exists():
            raise RuntimeError((dest/(passname+".log")).read_text(encoding="latin1")[-1200:])
        arr=np.atleast_2d(np.loadtxt(dest/(readback+".dat")))
        if res.returncode or arr.shape[1]!=6:raise RuntimeError(f"Incomplete {passname}")
        if passname in ("bias_scan","fine_scan"):
            edges=np.flatnonzero((arr[:-1,1]-target)*(arr[1:,1]-target)<=0)
            if len(edges)!=1:raise ValueError(f"{len(edges)} crossings of collector command {target}")
            pair=arr[edges[0]:edges[0]+2]
            servo=float(np.interp(target,pair[::-1,1],pair[::-1,2]))
    if abs(arr[0,1]-target)>.0001:raise ValueError("Selected servo does not reproduce the target bridge command")
    gain=1e5;rp2=10000.;reference=2.500
    chosen=rp2*(12/(reference+servo/gain)-1)
    inputs=dict(original_board_sha256=SHA,selection_board_sha256=board,source_seed_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                nominal_components=parts,RF1_ohm=38000.,RP2_ohm=rp2,precision_reference_V=reference,
                temperature_C=27,room_curve_C=25,room_TL431_Vref=2.495,room_TL431_Iref_A=2e-6,
                room_TL431_Vref_per_Vka=-.0014,room_reference_sha256=hashlib.sha256((dest/"reference.lib").read_bytes()).hexdigest(),
                DC_sample_anchor=.9,IF_anchor_A=device.anchor_A,
                line_V=50,load_A=5,J2_target_V=12.,bridge_target_command_V=target,
                solved_command_V=float(arr[0,1]),solved_servo_V=servo,solved_LED_mA=arr[0,3]*1e3,
                solved_cathode_V=float(arr[0,4]),solved_TL431_REF_V=float(arr[0,5]),precision_opamp_gain=gain,
                calculated_RP1_ohm=chosen,selected_RP1_ohm=round(chosen,2),
                steady_equation="RP1=RP2*(12/(2.500 + Vservo/100000) - 1). The precision integrator has no parallel leak.",
                scope="DC selection at 50 V and 5 A; confirm with a 40 ms switched check. The same physical value is used at every line.")
    (dest/"selection_result.json").write_text(json.dumps(inputs,indent=2))
    print(json.dumps(inputs,indent=2),flush=True)


if __name__=="__main__":main()
