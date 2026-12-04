"""Rebuild routed electrical fixtures and run selected groups in a separate evidence directory."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SIM=ROOT/"simulation_FW"
CHECK=HERE.parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    groups=("seeds","plug","interlock","timing","startup","line","power","receiver",
            "noise-corners","impedance","regulation","upper-load","overload","injection","summary","damping","commutation","delay","transient-summary","stored-energy")
    parser.add_argument("groups",choices=groups,nargs="+")
    for opt in ("board","params","calibration","work"):
        parser.add_argument("--"+opt,type=Path,required=True)
    parser.add_argument("--startup-assembly",type=Path,help="SHA-bound board-specific CC14 and reference population")
    parser.add_argument("--ngspice",default=os.getenv("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"))
    parser.add_argument("--layout-e-sim",type=Path,default=ROOT/"reference/Layout_E_stress",help="Original released double-pulse decks and meshes")
    a=parser.parse_args()
    if not a.ngspice:parser.error("Specify the ngspice console program with --ngspice or NGSPICE.")
    ng=str(Path(shutil.which(a.ngspice) or a.ngspice).resolve())
    board,params,cal,work=[getattr(a,k).resolve() for k in ("board","params","calibration","work")]
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    route=json.loads(params.read_text(encoding="utf-8-sig"))
    if route["board_sha256"]!=sha(board):parser.error("The board and extraction differ.")
    work.mkdir(parents=True,exist_ok=True)
    scope={"board":sha(board),"routed_parameters":sha(params),"room_calibration":sha(cal)}
    assembly_args=[]
    population=None
    if a.startup_assembly:
        assembly=a.startup_assembly.resolve()
        population=json.loads(assembly.read_text())
        if population["pcb_sha256"]!=scope["board"]:
            parser.error("The soft-start configuration belongs to another PCB.")
        assembly_args=["--startup-assembly",assembly]
        scope["startup_population"]=sha(assembly)
    manifest=work/"population.json"
    if manifest.exists() and json.loads(manifest.read_text())!=scope:
        parser.error("Choose a new directory for the changed board, extraction or population.")
    if not manifest.exists():
        manifest.write_text(json.dumps(scope,indent=2))
    native=work/"native"; tests=work/"tests"; raw=work/"primary"; evidence=work/"evidence"
    native_cases=native/"cases"
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",OMP_NUM_THREADS="1",PYTHONUNBUFFERED="1",NGSPICE=ng)
    logfile=work/("commands_"+"_".join(a.groups)+".log")
    def run(script,*args):
        argv=[sys.executable,str(script),*map(str,args)]
        print(subprocess.list2cmdline(argv),flush=True)
        with logfile.open("a",encoding="utf-8") as log:
            log.write("\n"+subprocess.list2cmdline(argv)+"\n");log.flush()
            subprocess.run(argv,env=env,cwd=ROOT,creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0),
                           stdout=log,stderr=subprocess.STDOUT,check=True)
    fixed=["--ngspice",ng,"--params",params]
    original=[*fixed,"--work",raw,"--out",evidence/"system","--workers","1"]
    route_case=[*fixed,"--board",board,"--calibration",cal,"--inputs",native/"inputs","--work",tests]
    loop=[*fixed,"--seed-dir",native_cases,"--calibration",cal]
    for group in a.groups:
        if group=="seeds":
            run(HERE/"native_seeds.py",*fixed,"--board",board,"--work",native)
        elif group=="plug":
            vendor=CHECK/"wurth_vendor"
            run(vendor/"check.py",*fixed,"--board",board,"--work",work/"plug-cache","--out",evidence/"plug","--jobs",1)
            run(vendor/"figures.py","--results",evidence/"plug")
        elif group=="interlock":
            for study in ("driver","firmware","curves","threshold","disconnect","sequence"):
                run(SIM/"studies.py",study,*original)
            for name in ("enable_sequence","welded_fault","j7_hotplug","j7_powerup","j7_practical"):
                run(SIM/(name+".py"),*original,*(assembly_args if name=="enable_sequence" else []))
            run(SIM/"run.py","reconnect",*original)
            run(CHECK/"precharge_energy.py","--sequence",evidence/"system/sequence_ngspice.csv",
                "--out",evidence/"system/precharge_energy_vs_curve.csv")
        elif group=="timing":
            run(CHECK/"wurth_timing/replay.py",*fixed,"--primary",native,"--calibration",cal,"--out",evidence/"timing","--workers",1)
        elif group=="startup":
            for suite in ("startup","window"):run(HERE/"build_cases.py",suite,*route_case,*assembly_args)
            run(HERE/"startup_results.py","--work",tests,"--out",evidence/"startup")
        elif group=="delay":
            run(HERE/"startup_delay.py","--startup",tests/"startup","--out",evidence/"startup-delay","--ngspice",ng)
        elif group in ("line","power","receiver"):
            run(HERE/"build_cases.py",group,*route_case)
            if group=="line":
                run(CHECK/"disturbances/analyze.py","line","--line-case",tests/"line/40","--out",evidence/"line")
        elif group=="noise-corners":
            for suite in ("emi","emi_1836","emi_vendor"):
                run(SIM/"studies.py",suite,*original,"--measured-bridge",tests/"receiver")
            run(HERE/"build_cases.py","limiting_receiver",*route_case,"--worst-corners",evidence/"system/vendor_passive_emi.json")
            independent=tests/"regulation/60/bridge_current_adaptive.csv"
            extra=["--regulated",tests/"regulation"] if independent.is_file() else []
            run(HERE/"score_receiver.py","--work",tests,"--inputs",native/"inputs","--out",evidence/"receiver",
                "--ngspice",ng,*extra)
        elif group=="impedance":
            run(CHECK/"input_frequency/middlebrook.py",*original,"--evidence-dir",evidence/"impedance")
        elif group=="regulation":
            run(CHECK/"optical_nonlinearity/regulated_and_return.py",*loop,"--board",board,"--out",tests/"regulation","--after-ms",20)
        elif group=="upper-load":
            for v in (60,40,50):
                warm=20 if v==60 else 2
                run(CHECK/"optical_nonlinearity/settled_pilot.py",*loop,"--line",v,"--corner","upper_reference",
                    "--warm-ms",warm,"--after-ms",20,"--out",tests/f"upper-load/{v}")
        elif group=="overload":
            actual=["--cc14-uf",population["CC14_uF"]["typ"]] if population else []
            run(CHECK/"optical_nonlinearity/requalify.py",*loop,"--group","overload","--out",tests/"protection","--workers",1,*actual)
        elif group=="injection":
            run(CHECK/"optical_nonlinearity/fast_injection.py",*loop,"--out",tests/"injection")
        elif group=="stored-energy":
            run(HERE/"stored_energy.py","--cases",tests/"power","--out",evidence/"stored-energy","--ngspice",ng)
        elif group=="summary":
            native40=tests/"regulation/40"; window=evidence/"regulated-40-pre-event"; snapshot=window/"source"
            if not (snapshot/"source_receipt.json").is_file() and not (native40/"result.csv").is_file():
                run(HERE/"read_regulation_window.py","--source",native40,"--capture-to",snapshot,"--board",board,"--out",window)
            source40=["--pre-event-40",snapshot] if (snapshot/"source_receipt.json").is_file() else []
            run(HERE/"full_load_results.py","--work",tests,"--regulated",tests/"regulation",
                "--params",params,"--energy",evidence/"stored-energy/storage_power.csv",
                "--e-boundary",evidence/"layout-E-endpoints/layout_E_boundary_and_storage.csv","--out",evidence/"power",*source40)
            run(HERE/"terminal_power_crosscheck.py","--regulated",tests/"regulation","--power",tests/"power",
                "--energy",evidence/"stored-energy/storage_power.csv","--params",params,"--out",evidence/"power",*source40)
        elif group=="transient-summary":
            run(HERE/"score_transients.py","--tests",tests,"--board",board,"--out",evidence/"transients")
        elif group=="damping":
            from read_regulation_window import read_regulation_window
            dest=evidence/"damping";dest.mkdir(parents=True,exist_ok=True)
            with (dest/"currents.csv").open("w",newline="",encoding="utf-8") as file:
                w=csv.writer(file);w.writerow(["line_V","isource","ifilm1_rms","ifilm2_rms","ifilm3_rms","board_sha256","measured_board_sha256","source_case_sha256","source_result_sha256","measurement_method","source_kind"])
                for v in (40,50,60):
                    snapshot=evidence/"regulated-40-pre-event/source"
                    prefix=v==40 and (snapshot/"source_receipt.json").is_file()
                    case=snapshot if prefix else tests/f"regulation/{v}"
                    report=case/("case.log" if prefix else "result.csv")
                    r,origin=read_regulation_window(case,scope["board"],snapshot if prefix else None)
                    conf=json.loads((case/"conditions.json").read_bytes());deck=(case/"case.cir").read_text(encoding="latin1")
                    probes=[f"meas tran ifilm{i+1}_rms rms i(Lfoil{i}) from=39m to=40m" for i in range(3)]
                    if conf["opening_s"]<.04 or not all(q in deck for q in probes):
                        raise ValueError(f"{v} V lacks a complete 39–40 ms loaded damping-current window")
                    w.writerow([v,r["isource"],*(r[f"ifilm{i}_rms"] for i in (1,2,3)),scope["board"],
                                r.get("measured_board_sha256") or scope["board"],sha(case/"case.cir"),sha(report),origin,
                                "retained original pre-event" if prefix else "regulation result"])
            run(CHECK/"damping/replay.py","--ngspice",ng,"--seed",native_cases/"regulated/60/case.cir",
                "--board",board,"--power-csv",dest/"currents.csv","--out",dest)
            if (tests/"power/60/metrics.json").is_file():
                run(CHECK/"damping/replay.py","--ngspice",ng,"--seed",native_cases/"regulated/60/case.cir",
                    "--board",board,"--short-window-bias",tests/"power/60","--out",dest/"short_window_bias")
        elif group=="commutation":
            for name in ("dc_mesh","edge_mesh"):
                run(CHECK/"bridge/stress.py","prepare","--layout-e",a.layout_e_sim.resolve(),"--routed",params,
                    "--mesh",params.parent/name,"--output",tests/"forced_edges")
            run(CHECK/"bridge/stress.py","run","--ngspice",ng,"--jobs",1,"--output",tests/"forced_edges")
        print("Completed",group,flush=True)


if __name__=="__main__":
    main()
