"""Verify the five routed output-capacitor branches and the six 60 V power devices."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys
import numpy as np
from output_branch_replay import run as bank_run, write
from output_bus import extract
import output_sharing
from secondary_corners import build_and_run
H=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()

def validate(p,board):
    if H(p/"case.cir")!=json.loads((p/"conditions.json").read_bytes())["deck_sha256"]:
        raise ValueError(f"{p} differs from its calibrated native source.")
    if board not in (p/"case.cir").read_text(encoding="latin1"):
        raise ValueError(f"{p} belongs to another PCB.")
    return p

def forced(base,dest,board,power,regulated):
    receipts=[]
    for p in sorted((base/"60V").glob("*/*")):
        if not (p/"stress_result.json").is_file():continue
        row=json.loads((p/"stress_result.json").read_text())
        if row[3]!=board or row[4]!="complete":raise ValueError(f"Unscored 60 V case {p}")
        text=(p/"case.cir").read_text(encoding="latin1")
        refs=("Q1","Q2") if "LpcV1 bus" in text else ("Q3","Q4") if "LpcV3 bus" in text else ()
        if not refs:raise ValueError(f"No physical leg mapping in {p}")
        wave=np.genfromtxt(p/"waveform.csv",names=True,delimiter=",")
        for side,ref in zip(("H","L"),refs):
            die=max(wave["Vds_die_"+side]);lead=max(wave["Vds_lead_"+side])
            receipts.append(dict(PCB=board,J1_V=60,reference=ref,fixture=p.parent.name,witness=p.name,
                    max_die_V=die,max_terminal_V=lead,rating_V=200,margin_to_200V=200-max(die,lead),deck_SHA256=H(p/"case.cir")))
    if len(receipts)!=34:raise ValueError(f"Expected 17 completed high-line witnesses, found {len(receipts)//2}")
    write(dest/"forced_Q1_Q4_60V.csv",receipts)
    summary=[]
    for part in ("Q1","Q2","Q3","Q4"):
        cases=[r for r in receipts if r["reference"]==part]
        die=max(cases,key=lambda r:r["max_die_V"]);lead=max(cases,key=lambda r:r["max_terminal_V"])
        summary.append(dict(board_sha256=board,J1_V=60,reference=part,peak_die_V=die["max_die_V"],
                            die_max_fixture=die["fixture"]+"/"+die["witness"],peak_terminal_V=lead["max_terminal_V"],
                            terminal_max_fixture=lead["fixture"]+"/"+lead["witness"],rating_V=200,
                            margin_V=200-max(die["max_die_V"],lead["max_terminal_V"])))
    write(dest/"forced_individual_envelope.csv",summary)
    if (dest/"secondary_guard_individual.csv").is_file() and (regulated/"result.csv").is_file():
        device_voltage_figure(dest,board,summary,power,regulated)


def device_voltage_figure(out,board,forced_rows,power,regulated):
    """Compare individual rectifier and MOSFET voltages across the four physical model fixtures."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with (out/"secondary_guard_individual.csv").open(newline="",encoding="utf-8") as file:
        running=list(csv.DictReader(file))
    if any(row["board_sha256"]!=board for row in running):
        raise ValueError("High-line power-stage results belong to a different PCB")
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"revised_cases"))
    from warm_equivalence import verify_result
    with (regulated/"result.csv").open(newline="",encoding="utf-8-sig") as file:
        warm,=csv.DictReader(file)
    if float(warm["end_time"])<.04:raise ValueError("Incomplete warmed device-stress sample")
    origin=verify_result(regulated,warm,board)
    native=validate(power,board)
    met=json.loads((native/"metrics.json").read_bytes())
    if met["end_time"]<.00079999:raise ValueError("Incomplete detailed power-stage sample")
    circuit=(regulated/"case.cir").read_text(encoding="latin1")
    if "Bd1 da1 x" not in circuit or "Bd2 da2 x" not in circuit:
        raise ValueError("Check the rectifier model labels for this revision")
    devices=[];system=[]
    for ref in ("Q1","Q2","Q3","Q4","D1","D2"):
        detail=max((r for r in running if r["component"]==ref),key=lambda r:float(r["peak_V"]))
        rating=float(detail["rating_V"]);peak=float(detail["peak_V"])
        witness=f'{detail["transformer"]} transformer, {detail["temp_C"]} °C, {detail["each_secondary_path_nH"]} nH per half, {detail["maximum_timestep_ns"]} ns maximum step'
        detail_peak=peak
        kind="Detailed full bridge, ST rectifier"
        metric=("eng_"+ref.lower()+"_peak_vds") if ref.startswith("Q") else ("eng_"+ref.lower()+"_peak_reverse_v")
        if not any(s.startswith("meas tran "+metric+" max ") and s.endswith("from=39.9m to=40m") for s in circuit.splitlines()):
            raise ValueError(f"{ref} lacks its measured 39.9–40.0 ms voltage probe")
        fast=float(met[ref.lower()+"pk"]);warm_peak=float(warm[metric])
        measured_sha=warm.get("measured_board_sha256") or board
        system.append(dict(board_sha256=board,measured_board_sha256=measured_sha,fixture="Warmed full converter",reference=ref,J1_V=60,load_A=5,
                           frequency_Hz=200000,window_ms="39.9–40.0",maximum_step_ns=55,peak_V=warm_peak,
                           rectifier_model="Smooth 0.66 V forward, 14 mΩ slope",source_evidence=origin,assessed_case_sha256=H(regulated/"case.cir"),
                           measured_case_sha256=warm.get("measured_case_sha256") or H(regulated/"case.cir"),result_sha256=H(regulated/"result.csv")))
        system.append(dict(board_sha256=board,measured_board_sha256=board,fixture="Detailed power stage, nominal",reference=ref,J1_V=60,load_A=5,
                           frequency_Hz=200000,window_ms="0.7–0.8",maximum_step_ns=3,peak_V=fast,
                           rectifier_model="Smooth 0.66 V forward, 14 mΩ slope, 5 nH per half",source_evidence="native",assessed_case_sha256=H(native/"case.cir"),
                           measured_case_sha256=H(native/"case.cir"),result_sha256=H(native/"metrics.json")))
        if fast>peak:
            peak=fast;kind="Detailed full bridge, smooth rectifier";witness="700–800 µs, 5 nH per half, 3 ns maximum step"
        if warm_peak>peak:
            peak=warm_peak;kind="Warmed full converter, smooth rectifier";witness="39.9–40.0 ms, 5 A, 415.52 µH magnetizing / 1.61856 µH total leakage, 0.66 V / 14 mΩ rectifier, 55 ns maximum step"
        lead=die=None
        if ref.startswith("Q"):
            fp=next(r for r in forced_rows if r["reference"]==ref)
            die=fp["peak_die_V"];lead=fp["peak_terminal_V"]
            if max(die,lead)>peak:
                peak=max(die,lead);kind="Forced commutation"
                witness=fp["die_max_fixture"] if die>=lead else fp["terminal_max_fixture"]
        devices.append(dict(board_sha256=board,J1_V=60,reference=ref,rating_V=rating,
                            complete_bridge_peak_V=max(detail_peak,fast,warm_peak),ST_detailed_peak_V=detail_peak,
                            nominal_detailed_peak_V=fast,warmed_nominal_peak_V=warm_peak,forced_die_V=die,forced_terminal_V=lead,
                            worst_observed_V=peak,margin_V=rating-peak,limiting_fixture=kind,conditions=witness))
    write(out/"high_line_device_envelope.csv",devices)
    write(out/"regulated_device_observations.csv",system)
    fig,ax=plt.subplots(figsize=(8,4.4))
    fig.subplots_adjust(left=.095,right=.98,bottom=.18,top=.81)
    fig.suptitle("Power-device voltage stress at 60 V",x=.095,ha="left",fontsize=15)
    ax.set_title("5 A full converter, detailed ST rectifier and forced commutation",loc="left",fontsize=10,color="#495963")
    for idx,row in enumerate(devices):
        peak=row["worst_observed_V"];rating=row["rating_V"]
        color="#37647a" if idx<4 else "#a16b35"
        ax.bar(idx,peak,width=.51,color=color)
        ax.vlines(idx,peak,rating,color="#52616a",linewidth=1)
        ax.hlines(rating,idx-.13,idx+.13,color="#343e46",linewidth=1.5)
        ax.text(idx,peak*.5,f"{peak:.1f} V",color="white",ha="center",va="center",fontsize=9)
        ax.text(idx,rating+5,f"{rating:g} V",ha="center",va="bottom",fontsize=8)
    ax.set_xticks(range(len(devices)),[r["reference"] for r in devices])
    ax.set_ylabel("Device voltage (V)")
    ax.set_ylim(0,225);ax.set_axisbelow(True);ax.grid(axis="y",alpha=.22)
    ax.spines[["top","right"]].set_visible(False)
    fig.text(.095,.06,"Bars show the highest simulated voltage. Upper marks show the component rating.",fontsize=8)
    fig.text(.095,.022,"Layout F  ·  "+board[:16],fontsize=8,color="#495963")
    fig.savefig(out/"high_line_device_envelope.png",dpi=180)
    plt.close(fig)

def score(out,board):
    rows=list(csv.DictReader((out/"secondary_sensitivity.csv").open()))
    files=[]
    if len(rows)!=5:raise ValueError("Five 60 V rectifier cases must complete before scoring")
    for r in rows:
        limits={"D1":(float(r["D1_reverse_V"]),120,"reverse"),"D2":(float(r["D2_reverse_V"]),120,"reverse")}
        for i in range(1,5):
            limits[f"Q{i}"]=(max(float(r[f"Q{i}_die_V"]),float(r[f"Q{i}_lead_V"])),200,"larger of die and terminal")
        for part,(value,rating,basis) in limits.items():
            files.append(dict(board_sha256=board,J1_V=60,J2_load_A=5,component=part,peak_V=value,
                       rating_V=rating,margin_V=rating-value,measurement=basis,temp_C=r["diode_temperature_C"],
                       each_secondary_path_nH=r["half_secondary_path_nH"],maximum_timestep_ns=r["maxstep_ns"],
                       transformer=r["transformer_fixture"],J2_mean_V=r["J2_mean_V"],L1_mean_A_in_window=r["Iout_mean_A"]))
    write(out/"secondary_guard_individual.csv",files)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(10,4.4),layout="constrained")
    fig.suptitle("60 V / 5 A device-voltage stress · detailed Layout F · "+board[:12],fontsize=12)
    for ax,parts,rating in ((axes[0],("D1","D2"),120),(axes[1],("Q1","Q2","Q3","Q4"),200)):
        for idx,r in enumerate(rows):
            active=[f for f in files if f["temp_C"]==r["diode_temperature_C"] and
                    f["each_secondary_path_nH"]==r["half_secondary_path_nH"] and
                    f["maximum_timestep_ns"]==r["maxstep_ns"] and f["transformer"]==r["transformer_fixture"]]
            byref={f["component"]:f["peak_V"] for f in active}
            x=np.arange(len(parts))+(idx-2)*.12
            guard=r["transformer_fixture"]=="guarded"
            label=f'{r["diode_temperature_C"]} °C, {r["half_secondary_path_nH"]} nH, {r["maxstep_ns"]} ns, {r["transformer_fixture"]}'
            ax.scatter(x,[byref[name] for name in parts],marker="D" if guard else "o",label=label,s=36)
        ax.axhline(rating,color="#353e46",ls="--",lw=1,label="Datasheet voltage rating")
        ax.set_xticks(np.arange(len(parts)),parts)
        ax.grid(axis="y",alpha=.22)
        ax.set_ylim(0,1.08*rating)
        ax.set_xlabel("Peak over 700–800 µs")
        ax.set_ylabel("Reverse voltage (V)" if parts[0]=="D1" else "Larger of die and terminal VDS (V)")
        ax.spines[["top","right"]].set_visible(False)
    axes[1].legend(fontsize=7,loc="center right")
    fig.savefig(out/"secondary_guard_individual.png",dpi=180)
    plt.close(fig)
    mismatch=list(csv.DictReader((out/"output_bank_tolerance.csv").open()))
    bounds=[]
    for part in ("C3","C7","C8","C9","C10"):
        selected=[r for r in mismatch if r["reference"]==part]
        worst=max(selected,key=lambda r:float(r["AC_rms_A"]))
        bounds.append(dict(board_sha256=board,reference=part,J1_V=worst["input_V"],J2_load_A=5,
                         ESR_C_spread=worst["corner"],AC_rms_A=worst["AC_rms_A"],rating_A=worst["rated_hot_100kHz_A"],
                         headroom_A=float(worst["rated_hot_100kHz_A"])-float(worst["AC_rms_A"])))
    write(out/"worst_capacitor_sharing.csv",bounds)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modes",nargs="+",choices=["extract","sharing","diodes","forced","score","envelope"])
    for name in ["board","params","power","out"]:parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--ngspice",required=True)
    parser.add_argument("--forced",type=Path)
    parser.add_argument("--regulated",type=Path,help="Directory containing the authenticated nominal 60 V full converter")
    a=parser.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    fp=H(a.board)
    if json.loads(a.params.read_bytes())["board_sha256"]!=fp:raise ValueError("Board/extraction mismatch")
    folders={v:validate(a.power/str(v),fp) for v in (40,50,60)} if {"sharing","diodes"}.intersection(a.modes) else {}
    exe=str(Path(shutil.which(a.ngspice) or a.ngspice).resolve())
    matrix=out/"output_bus_fine.json"
    if "extract" in a.modes:
        extract(.5,13,matrix,source=a.params.parent/"native_copper.json.gz")
    if "sharing" in a.modes:
        m=json.loads(matrix.read_text())
        if m["board_sha256"]!=fp:raise ValueError("Mismatched output mesh")
        rows=[];winds=[]
        for v in (40,50,60):
            r,w=bank_run((v,folders[v],exe,out/"output_branch_fine_cases",m))
            rows.extend(r);winds.extend(w)
            write(out/"output_capacitor_currents.csv",rows)
            write(out/"winding_currents_detailed.csv",winds)
            print("Capacitor current, J1",v,"V",flush=True)
        output_sharing.HERE=out
        output_sharing.main()
    if "diodes" in a.modes:
        build_and_run(folders[60],out,exe,board_sha256=fp)
    if "score" in a.modes:score(out,fp)
    warm=a.regulated or a.power.parent/"regulation/60"
    if "forced" in a.modes:forced(a.forced,out,fp,a.power/"60",warm)
    elif "envelope" in a.modes:
        with (out/"forced_individual_envelope.csv").open(newline="",encoding="utf-8") as file:
            rows=list(csv.DictReader(file))
        if len(rows)!=4 or any(row["board_sha256"]!=fp for row in rows):raise ValueError("Wrong set of forced-switching observations")
        for row in rows:
            for field in ("peak_die_V","peak_terminal_V"):row[field]=float(row[field])
        device_voltage_figure(out,fp,rows,a.power/"60",warm)

if __name__=="__main__":main()
