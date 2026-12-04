"""Reproduce the routed Layout F simulation package in a dedicated scratch directory."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
BOARD_SHA = "ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab"
GROUPS = ("seeds", "plug", "interlock", "timing", "startup", "delay", "line", "power",
          "receiver", "regulation", "noise-corners", "impedance", "upper-load", "overload", "transient-summary", "stored-energy", "summary",
          "damping", "commutation")
CAL = Path("verification_FW/optical_nonlinearity/RP1_28k7_11n_delayed_UV/selection_result.json")
STARTUP = Path("startup_population.json")
UPPER = Path("verification_FW/optical_nonlinearity/pilot_28k7_assist_upper60/reference.lib")

def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def verify_generated_text(expected, actual):
    # The source release was generated on Windows. Only regenerated text uses
    # native line endings; all original files retain their byte-level SHA-256 checks.
    reference = expected.read_bytes().replace(b"\r\n", b"\n")
    replay = actual.read_bytes().replace(b"\r\n", b"\n")
    if replay != reference:
        raise ValueError(f"Regenerated text differs from the release: {expected.name}")


def verify():
    board = ROOT / "KiCad/Group15_FullBridge.kicad_pcb"
    params = ROOT / "extraction/qualified_params.json"
    if digest(board) != BOARD_SHA:
        raise ValueError("This KiCad board differs from the released revision.")
    for p in (params, ROOT/"extraction/routed.json", ROOT/"extraction/dc_mesh/manifest.json",
              ROOT/"extraction/edge_mesh/manifest.json"):
        if json.loads(p.read_bytes())["board_sha256"] != BOARD_SHA:
            raise ValueError(f"{p} belongs to another board.")
    startup = json.loads((ROOT/"simulator"/STARTUP).read_bytes())
    if startup["pcb_sha256"] != BOARD_SHA:
        raise ValueError("The soft-start population belongs to another PCB.")
    manifest = json.loads((ROOT/"input_hashes.json").read_text())
    for name, expected in manifest.items():
        # Preserve the signed release launcher alongside this portable edition.
        archived = ROOT/("reproduce_original.py" if name == "reproduce.py" else name)
        if digest(archived) != expected:
            raise ValueError(f"Incorrect simulator/extraction input: {name}")
    design=json.loads((ROOT/"project_hashes.json").read_bytes())
    for name,expected in design.items():
        if digest(ROOT/name)!=expected:
            raise ValueError(f"Changed KiCad, figure or verification document: {name}")
    calibration = ROOT/"simulator"/CAL
    selected = json.loads(calibration.read_bytes())
    if (selected["selected_RP1_ohm"], selected["load_A"], selected["line_V"]) != (37999.50, 5, 50):
        raise ValueError("Unexpected calibration point.")
    if selected["room_reference_sha256"] != digest(calibration.with_name("reference.lib")):
        raise ValueError("The nominal TL431 library differs from calibration.")
    print(f"Board {BOARD_SHA}; {len(manifest)} source and extracted inputs and {len(design)} project outputs verified.", flush=True)
    return board, params

def verify_captures():
    results=ROOT/"results"
    with (results/"fingerprints.csv").open(encoding="utf-8-sig",newline="") as stream:
        rows=list(csv.DictReader(stream))
    if not rows:
        raise ValueError("The simulation capture manifest is empty.")
    seen=set()
    for row in rows:
        name=row["relative_file"]
        path=results/name
        if name in seen or not path.is_file() or path.stat().st_size!=int(row["bytes"]) or digest(path)!=row["sha256"]:
            raise ValueError(f"Incorrect saved simulation result: {name}")
        seen.add(name)
    with (results/"input_filter/Evidence.csv").open(encoding="utf-8-sig",newline="") as stream:
        for row in csv.DictReader(stream):
            path=ROOT/row["release_relative_file"]
            if not path.is_file() or path.stat().st_size!=int(row["bytes"]) or digest(path)!=row["sha256"]:
                raise ValueError(f"Input-filter source differs from the worked example: {path}")
    status=json.loads((results/"comparison/comparison_status.json").read_bytes())
    if status["board_SHA256"]!=BOARD_SHA:
        raise ValueError("The comparison belongs to another PCB.")
    folder=results/"regulation/40"
    receipt=json.loads((folder/"return_replay_receipt.json").read_bytes())
    with (folder/"result.csv").open(newline="",encoding="utf-8-sig") as file:
        result,=csv.DictReader(file)
    if (receipt["board_sha256"]!=BOARD_SHA or receipt["result_csv_sha256"]!=digest(folder/"result.csv")
        or receipt["method"]!=result["return_evidence_method"]):
        raise ValueError("The 40 V return summary differs from its capture.")
    for member,expected in receipt["files_sha256"].items():
        if digest(folder/member)!=expected:raise ValueError(f"40 V observation differs: {member}")
    if receipt["method"]=="observed_return_only" and (result.get("recovered_ms") or not status.get("open_checks")):
        raise ValueError("A truncated 40 V return must retain its open settling check.")
    print(f"Verified {len(seen)} archived result files.",flush=True)
    return status

def run(argv, directory, env, log=None):
    cmd = list(map(str, argv))
    print(subprocess.list2cmdline(cmd), flush=True)
    with (directory/"replay_commands.txt").open("a", encoding="utf-8") as history:
        history.write(subprocess.list2cmdline(cmd)+"\n")
    opts = dict(cwd=directory, env=env, check=True, stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    if log is None:
        subprocess.run(cmd, **opts)
    else:
        with log.open("w", encoding="utf-8") as output:
            subprocess.run(cmd, stdout=output, stderr=subprocess.STDOUT, **opts)

def smoke(src, out, ng, env):
    """Run the entire 60 V plug-in witness and a short 50 V settled-population check."""
    def measure(text, key):
        m = re.search(r"(?im)^\s*"+key+r"\s*=\s*([-+e.\d]+)", text)
        if not m:raise ValueError("Missing physical output "+key)
        return float(m[1])
    def simulate(name, sp):
        directory = out/name
        directory.mkdir(parents=True, exist_ok=True)
        run([ng, "-b", "-o", "native.log", sp], directory, env, directory/"console.log")
        log = (directory/"native.log").read_text(errors="replace")
        if re.search(r"simulation\(s\) aborted|timestep too small|fatal error|^error:", log, re.I|re.M):
            raise ValueError(f"Incomplete ngspice run in {directory}")
        return log
    plug = out/"plug_60V"
    regulation = out/"regulated_50V"
    for folder in (plug, regulation):
        shutil.copytree(src/"examples"/folder.name, folder, dirs_exist_ok=True)
    known = json.loads((plug/"result.json").read_text())
    signed_text=(plug/"case.cir").read_text(encoding="latin1").encode("latin1")
    if hashlib.sha256(signed_text).hexdigest() != known["deck_sha256"]:
        raise ValueError("The physical plug-in deck differs from its regression record.")
    log = simulate("plug_60V", "case.cir")
    fields = {"J1_peak_A":"peak", "winding_max_V":"lcon_max", "winding_min_V":"lcon_min"}
    values = {k:measure(log, code) for k, code in fields.items()}
    for key, value in values.items():
        if abs(value-known[key]) > max(.01, abs(known[key])*.001):
            raise ValueError(f"{key} differs materially from the saved simulation.")
    conditions = json.loads((regulation/"conditions.json").read_text())
    text = (regulation/"case.cir").read_text(encoding="latin1")
    if (conditions["case_sha256"] != digest(regulation/"case.cir")
            or conditions["reference_lib_sha256"] != digest(regulation/"reference.lib")
            or "Racc_top out accp 37999.50" not in text or BOARD_SHA not in text):
        raise ValueError("Invalid calibrated deck or its operating-point model.")
    pre, marker, tail = text.partition("\n.control")
    if not marker:raise ValueError("Missing ngspice control section.")
    pre, count = re.subn(r"(?im)^\.tran .*$", ".tran 55n 400u 0 55n uic", pre)
    if count!=1:raise ValueError("Unexpected switched deck.")
    # Circuit, ICs and both closed loops are retained. The temporary initial J2 clamp opens at 300 us.
    tail = """
.control
set numdgt=12
run
let end_time=time[length(time)-1]
print end_time
meas tran smoke_j2_mean AVG v(out) from=350u to=400u
meas tran smoke_bus_mean AVG v(bus) from=350u to=400u
meas tran smoke_latch MAX v(mem) from=350u to=400u
quit
.endc
.end
"""
    (regulation/"400us.cir").write_text(pre+tail, encoding="latin1")
    log = simulate("regulated_50V", "400us.cir")
    reg = {k:measure(log,k) for k in ("end_time","smoke_j2_mean","smoke_bus_mean","smoke_latch")}
    if reg["end_time"]<.00039999 or not 11<reg["smoke_j2_mean"]<13 or not 45<reg["smoke_bus_mean"]<55 or reg["smoke_latch"]>=.5:
        raise ValueError(f"Short switched replay failed: {reg}")
    result = dict(PCB=BOARD_SHA, RP1_ohm=37999.5, plug_60V=values, regulated_50V=reg,
                  scope="Portable regression only; full qualification uses the 40 ms settled window.")
    (out/"smoke_results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default=os.environ.get("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"))
    parser.add_argument("--work", type=Path, default=ROOT.parent/(ROOT.name+"_runs"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--captured", action="store_true", help="Verify and rescore archived evidence without running ngspice (default)")
    mode.add_argument("--full", action="store_true", help="Run the independent ngspice qualification and long switched transients")
    mode.add_argument("--verify-only", action="store_true", help="Verify immutable input fingerprints without simulation")
    mode.add_argument("--smoke", action="store_true", help="Short physical and calibrated full-bridge replays")
    mode.add_argument("--groups", nargs="+", choices=(*GROUPS, "calibration", "high-nr", "layout-e-endpoints", "bank-stress", "recovery-comparison", "choke-floor", "control", "injection", "score-injection", "input-filter-note", "score-input-filter", "return-clamp", "comparison"), help="Selected groups in dependency order")
    args = parser.parse_args()
    board, params = verify()
    if args.verify_only:return
    captured=args.captured or not(args.full or args.groups or args.smoke)
    frozen_status=verify_captures() if captured else None
    ng = Path(shutil.which(args.ngspice) or args.ngspice).resolve() if args.ngspice else None
    score_only=captured or (args.groups and set(args.groups)<= {"score-input-filter","score-injection"})
    if not score_only and (ng is None or not ng.is_file()):
        parser.error("Pass --ngspice or set NGSPICE to the ngspice 47 console executable.")
    w = args.work.resolve()
    if w==ROOT or ROOT in w.parents or w in ROOT.parents:
        parser.error("Choose a separate scratch directory outside the release. Short paths work best on Windows.")
    w.mkdir(parents=True,exist_ok=True)
    marker = w/"replay_source.json"
    identity = {"board":BOARD_SHA,"inputs":digest(ROOT/"input_hashes.json")}
    if marker.is_file() and json.loads(marker.read_text())!=identity:
        parser.error("This scratch directory belongs to another source bundle. Supply a new directory.")
    if not marker.is_file() and any(w.iterdir()):parser.error("Choose an empty scratch directory.")
    marker.write_text(json.dumps(identity,indent=2))
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", OMP_NUM_THREADS="1",
               MPLBACKEND="Agg", PYTHONUNBUFFERED="1", PYTHONUTF8="1")
    if ng is not None:env["NGSPICE"]=str(ng)
    src = w/"programs"
    shutil.copytree(ROOT/"simulator",src,dirs_exist_ok=True)
    if args.smoke:
        smoke(src,w/"smoke",ng,env)
        return
    chosen = (["score-injection","score-input-filter"] if captured else args.groups) or ["seeds","calibration",*GROUPS[1:],"layout-e-endpoints","high-nr","bank-stress","recovery-comparison","choke-floor","control","injection","input-filter-note","comparison"]
    common = ["--params",params,"--calibration",src/CAL]
    if ng is not None:common.extend(["--ngspice",ng])
    driver = src/"verification_FW/revised_cases/run_qualification.py"
    population = src/"verification_FW/compensation/phase_band/FW8_routed"
    primary = [g for g in chosen if g in GROUPS]
    def run_groups(groups):
        run([sys.executable,"-u",driver,*groups,*common,"--board",board,
             "--work",w/"qualification","--startup-assembly",src/STARTUP,"--layout-e-sim",src/"reference/Layout_E_stress"],w,env)
    if "calibration" in chosen:
        seeds=w/"qualification/native/cases"
        if "seeds" in primary or not (seeds/"regulated/50/case.cir").is_file():run_groups(["seeds"])
        primary=[g for g in primary if g!="seeds"]
        folder = src/CAL.parent.parent
        target = w/"independent_calibration"
        run([sys.executable,"-u",folder/"select_RP1.py","--selection",folder/"selection_28k7_11n_delayed_UV.json",
             "--seed-dir",seeds,"--params",params,"--ngspice",ng,"--out",target],w,env)
        fresh=json.loads((target/"selection_result.json").read_bytes())
        if fresh["selected_RP1_ohm"]!=37999.50 or fresh["selection_board_sha256"]!=BOARD_SHA:
            raise ValueError("The new-board 50 V calibration does not reproduce the frozen RP1 population.")
    if "layout-e-endpoints" in chosen or "summary" in primary:
        run([sys.executable,"-u",src/"verification_FW/revised_cases/layout_e_terminal.py",
             "--source-dir",src/"reference/Layout_E_stage","--baseline",src/"simulation_FW/source/Layout_E_full_load_efficiency.csv",
             "--out",w/"qualification/evidence/layout-E-endpoints","--ngspice",ng],w,env)
    if primary:run_groups(primary)
    if "high-nr" in chosen:
        run([sys.executable,"-u",src/"verification_FW/revised_cases/high_nr_replay.py",*common,
             "--work",w/"qualification","--board",board,"--population",src/STARTUP,
             "--out",w/"qualification/evidence/startup-high-NR","--cp3-uf","33","--end-s","3.0"],w,env)
    if "recovery-comparison" in chosen:
        run([sys.executable,"-u",src/"verification_FW/revised_cases/compare_recovery.py",*common,
             "--seed-dir",w/"qualification/native/cases","--out",w/"qualification/evidence/matched-recovery"],w,env)
    if "choke-floor" in chosen:
        run([sys.executable,"-u",src/"verification_FW/power/l1_floor_check.py","--ngspice",ng,
             "--overload60",w/"qualification/tests/protection/overload/60","--out",w/"qualification/evidence/choke-hot-floor"],w,env)
    if "bank-stress" in chosen:
        run([sys.executable,"-u",src/"verification_FW/bridge/check_forced_cache.py",
             "--bridge",src/"verification_FW/bridge","--forced",w/"qualification/tests/forced_edges",
             "--ngspice",ng,"--out",w/"qualification/evidence/output_bank_and_stress/cache_mutation_test.json"],w,env)
        run([sys.executable,"-u",src/"verification_FW/bridge/diode_probe.py",
             "--source",w/"qualification/tests/forced_edges/60V/recovery/A_25_4_2_2/case.cir",
             "--ngspice",ng,"--out",w/"qualification/evidence/output_bank_and_stress/forced_slew/current_polarity"],w,env)
        run([sys.executable,"-u",src/"verification_FW/power/routed_bank_and_stress.py",
             "extract","sharing","diodes","forced","score","--board",board,"--params",params,
             "--power",w/"qualification/tests/power","--out",w/"qualification/evidence/output_bank_and_stress",
             "--ngspice",ng,"--forced",w/"qualification/tests/forced_edges"],w,env)
        run([sys.executable,"-u",src/"verification_FW/power/forced_slew.py","--board",board,
             "--forced",w/"qualification/tests/forced_edges","--ngspice",ng,
             "--out",w/"qualification/evidence/output_bank_and_stress/forced_slew"],w,env)
        run([sys.executable,"-u",src/"verification_FW/power/correlate_power.py",
             "--power",w/"qualification/tests/power","--forced",w/"qualification/tests/forced_edges",
             "--results",w/"qualification/evidence/output_bank_and_stress","--reference",src/"reference/FW7_warm_power/original.json",
             "--out",w/"qualification/evidence/output_bank_and_stress/correlation"],w,env)
    if "control" in chosen:
        run([sys.executable,"-u",src/"verification_FW/compensation/qualified_population.py",
             "--selection",src/CAL,"--ngspice",ng,"--work",w/"control","--routed",params,
             "--nominal-tl431",(src/CAL).with_name("reference.lib"),"--upper-tl431",src/UPPER,
             "--population","FW8_routed","--revision","Routed Layout F / "+BOARD_SHA[:12]],w,env)
        if (w/"independent_calibration/selection_result.json").is_file():
            run([sys.executable,"-u",src/"verification_FW/compensation/trim_sensitivity.py","--ngspice",ng,
                 "--board",BOARD_SHA,"--calibration",src/CAL,"--routed-calibration",w/"independent_calibration/selection_result.json",
                 "--source",w/"control/native/FW8_routed/nominal/nominal_50V_filtered_fast/25",
                 "--out",population/"trim_sensitivity"],w,env)
    if "injection" in chosen:
        bode = population/"nominal/native_bode.csv"
        if not bode.is_file():raise ValueError("Run control before the switched comparison in this scratch directory.")
        run([sys.executable,"-u",src/"verification_FW/optical_nonlinearity/fast_injection.py",
             *common,"--seed-dir",w/"qualification/native/cases","--fast-reference",bode,
             "--out",w/"signed_injection"],w,env)
    if "score-injection" in chosen:
        data=ROOT/"results/injection"
        native=ROOT/"results/control/nominal/native_bode.csv"
        if not (data/"native_waveforms.npz").is_file() or not native.is_file():
            raise ValueError("The archived signed waveform or native return-ratio CSV is missing.")
        dest=w/"rescored_injection";shutil.copytree(data,dest,dirs_exist_ok=True)
        run([sys.executable,"-u",src/"verification_FW/optical_nonlinearity/fast_injection.py",
             *common,"--fast-reference",native,"--out",dest,"--score-only"],w,env)
    for mode in ("input-filter-note","score-input-filter"):
        if mode not in chosen:continue
        if mode=="input-filter-note":
            evidence=w/"qualification/evidence";control=population;target=evidence/"input_filter";regulated=w/"qualification/tests/regulation"
            for rel in ("closed_input/closed_input_impedance.png","warm_equivalence/warm_control_equivalence.json"):
                if (control/rel).is_file():
                    destination=evidence/"control"/rel
                    destination.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(control/rel,destination)
        else:
            evidence=ROOT/"results";control=evidence/"control";target=w/"rescored_input_filter/input_filter";regulated=evidence/"regulation"
            for rel in ("receiver/worked_200kHz_60V.png","receiver/three_boards_LISN.png","receiver/worked_window_60V.npz","receiver/limiting_configurations.csv",
                        "damping/damped_vs_shorted.png","damping/resistor_losses.csv","impedance/FW_three_impedances_command.png",
                        "impedance/FW_three_impedances_duty.png","control/closed_input/closed_input_impedance.png",
                        "control/warm_equivalence/warm_control_equivalence.json"):
                destination=target.parent/rel
                if (evidence/rel).is_file():
                    destination.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(evidence/rel,destination)
        run([sys.executable,"-u",src/"verification_FW/revised_cases/input_filter_note.py","--evidence",evidence,
             "--control",control,"--simulator",src,"--params",params,"--historical",ROOT/"comparison_sources/historical_boards.json",
             "--out",target,"--regulated",regulated],w,env)
    if "comparison" in chosen:
        run([sys.executable,"-u",src/"verification_FW/revised_cases/comparison_table.py","--params",params,
             "--board",board,"--control",population,"--work",w/"qualification","--cad",ROOT/"CAD_verification",
             "--injection-dir",w/"signed_injection","--out",w/"qualification/evidence/comparison"],w,env)
    if "return-clamp" in chosen:
        run([sys.executable,"-u",ROOT/"results/return-clamp/reproduce.py","--ngspice",ng,"--out",w/"return-clamp"],w,env)
    if captured:
        frozen=ROOT/"results/regulated-40-pre-event"
        recovered=w/"rescored_40V_pre_event"
        run([sys.executable,"-u",src/"verification_FW/revised_cases/read_regulation_window.py","--source",frozen/"source",
             "--board",board,"--out",recovered],w,env)
        verify_generated_text(frozen/"scope.json", recovered/"scope.json")
        for name in ("complete_measurement_windows.csv","pre_event_result.csv"):
            if digest(frozen/name)!=digest(recovered/name):raise ValueError(f"40 V native window differs: {name}")
        filter_capture = ROOT/"results/input_filter"
        filter_replay = w/"rescored_input_filter/input_filter"
        note = "Worked_harmonic_and_input_impedance.md"
        verify_generated_text(filter_capture/note, filter_replay/note)
        if digest(filter_capture/"Evidence.csv") != digest(filter_replay/"Evidence.csv"):
            raise ValueError("Archived input-filter calculation differs: Evidence.csv")
        waveform=json.loads((w/"rescored_injection/result.json").read_bytes())
        report={"board_sha256":BOARD_SHA,"comparison_rows":frozen_status["completed_rows"],"failed":frozen_status["failed"],"open_checks":frozen_status.get("open_checks",[]),
                "unscored":frozen_status["unscored"],"injection_crossover_Hz":waveform["crossover_Hz"],
                "injection_phase_margin_deg":waveform["phase_margin_deg"],"native_pre_event":json.loads((recovered/"scope.json").read_bytes())}
        (w/"captured_summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(f"Captured comparison: {report['comparison_rows']} rows. Failed: {report['failed']}. Unscored: {report['unscored']}.",flush=True)
        for item in report["open_checks"]:print(f"Open: {item['Measurement']} at {item['Operating condition']}. {item['Revised F']}.",flush=True)
        print(f"Signed switched injection: {waveform['crossover_Hz']:.3f} Hz, {waveform['phase_margin_deg']:.3f} degrees. Summary: {w/'captured_summary.json'}",flush=True)

if __name__=="__main__":
    main()
