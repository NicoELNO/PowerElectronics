"""Read completed warm full-load measurements without extending an interrupted transient."""
import argparse
import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

from warm_equivalence import verify_result


LIMIT_S = 0.040
NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def seconds(value):
    match = re.fullmatch(f"({NUMBER})([munp]?)", value, re.I)
    if not match:
        raise ValueError(f"Unknown ngspice time literal {value}")
    return float(match[1]) * {"": 1, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12}[match[2].lower()]


def completed_native_windows(source, board, check_waveforms=False):
    source = Path(source)
    cfg = json.loads((source / "conditions.json").read_text())
    deck = (source / "case.cir").read_text(encoding="latin1")
    log = (source / "case.log").read_text(encoding="latin1")
    if cfg["line_V"] != 40 or cfg["board_sha256"] != board or board not in deck:
        raise ValueError(f"Wrong native operating point or PCB in {source}")
    identity = {n: digest(source / n) for n in ("case.cir", "case.log", "reference.lib", "conditions.json", ".spiceinit", "spice.rc")}
    if cfg["case_sha256"] != identity["case.cir"] or cfg["reference_lib_sha256"] != identity["reference.lib"]:
        raise ValueError("Measured circuit or included model differs from its generated conditions")
    receipt = json.loads((source / "source_receipt.json").read_text())
    if not (receipt["board_sha256"] == board and receipt["line_V"] == 40
            and all(receipt["files"][n] == h for n,h in identity.items())):
        raise ValueError("Measured input, simulator configuration or original log differs from the frozen source")
    if check_waveforms:
        for n in ("bridge_current_adaptive.dat", "event_uniform.dat"):
            if digest(source / n) != receipt["files"][n]:
                raise ValueError(f"The original native capture changed: {n}")
    end = float(re.search(rf"(?m)^end_time\s*=\s*({NUMBER})", log)[1])
    abort = re.search(rf"(?mi)^doAnalyses: TRAN:.*?time\s*=\s*({NUMBER})[^\n]*", log)
    if not (abort and "simulation(s) aborted" in log and LIMIT_S < end < cfg["end_s"]
            and abs(float(abort[1])-end) < 1e-7 and abs(receipt["end_s"]-end) < 1e-12):
        raise ValueError("Unexpected native stop or insufficient simulated time")
    if cfg["opening_s"] <= LIMIT_S:
        raise ValueError("The fixed-load interval ends before 40 ms")

    measured = {m[1].lower():(float(m[2]),m[3]) for m in re.finditer(rf"(?m)^(\w+)\s*=\s*({NUMBER})([^\n]*)",log)}
    windows = []
    for m in re.finditer(r"(?mi)^\.?meas\s+tran\s+(\w+)\s+(\w+)\s+([^\n]*)",deck):
        name, kind, definition = m[1].lower(), m[2].lower(), m[3]
        frm = re.search(r"\bfrom\s*=\s*([^\s]+)",definition,re.I)
        to = re.search(r"\bto\s*=\s*([^\s]+)",definition,re.I)
        if not (frm and to):
            continue
        start, stop = seconds(frm[1]), seconds(to[1])
        if not (0 <= start < stop <= LIMIT_S + 1e-12):
            continue
        value, report = measured[name]
        # ngspice prints 6 significant digits in MEAS time stamps.
        tolerance = 8e-8
        declared = re.search(rf"from=\s*({NUMBER})\s+to=\s*({NUMBER})",report)
        at = re.search(rf"at=\s*({NUMBER})",report)
        if declared:
            if abs(float(declared[1])-start)>tolerance or abs(float(declared[2])-stop)>tolerance:
                raise ValueError(f"ngspice did not report the complete {name} window")
        elif at:
            if not (start-tolerance <= float(at[1]) <= stop+tolerance):
                raise ValueError(f"ngspice extremum for {name} lies outside the declared window")
        else:
            raise ValueError(f"No native measurement time witness for {name}")
        windows.append(dict(measure=name, operation=kind, from_s=start, to_s=stop, value=value,
                            ngspice_measurement=m[0].strip(), ngspice_report=report.strip()))
    row = {m["measure"]:m["value"] for m in windows}
    for name in ("mean_j1","mean_j2","eng_connector_w","eng_output_w","eng_cycle9_vpn_vs","eng_imag_max",
                 "ifilm1_rms","ifilm2_rms","ifilm3_rms","isource","secondary_if_a","settled_cmd_max"):
        if name not in row:
            raise ValueError(f"Missing measured quantity {name}")
    row.update(line_V=40, end_time=end, case_sha256=identity["case.cir"],
               reference_lib_sha256=identity["reference.lib"], board_sha256=board)
    provenance = dict(board_sha256=board, input_V=40, case_sha256=identity["case.cir"],
                      reference_lib_sha256=identity["reference.lib"], native_log_sha256=identity["case.log"],
                      measured_simulation_end_s=end, planned_simulation_end_s=cfg["end_s"],
                      last_qualified_s=LIMIT_S, load_removal_s=cfg["opening_s"],
                      diagnostic=abort[0], validated_native_measurements=len(windows),
                      scope="Only complete intervals ending at or before 40 ms. The later restoration is outside this certificate.")
    return row, windows, provenance


def read_regulation_window(folder, board, pre_event_40=None):
    folder = Path(folder)
    cfg = json.loads((folder / "conditions.json").read_text())
    if cfg["line_V"] == 40 and pre_event_40:
        row, _, details = completed_native_windows(pre_event_40, board)
        if (digest(folder / "case.cir") != details["case_sha256"]
                or digest(folder / "reference.lib") != details["reference_lib_sha256"]):
            raise ValueError("Requested circuit differs from the native pre-event snapshot")
        return row, "native, completed full-load window through 40 ms"
    with (folder / "result.csv").open(encoding="utf-8-sig",newline="") as file:
        row, = csv.DictReader(file)
    method = verify_result(folder,row,board)
    if row.get("return_evidence_method") in ("matched_native_replay","reconstructed_state_replay"):
        if float(row["end_time"]) < LIMIT_S:
            raise ValueError("The original simulation lacks the complete 40 ms full-load window")
    elif float(row["end_time"]) < cfg["end_s"]-1e-8:
        raise ValueError("The native regulation run is incomplete")
    return row, method


def write_rows(path, rows):
    with path.open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,rows[0]);writer.writeheader();writer.writerows(rows)


def snapshot_interrupted_source(source, dest, board):
    """Freeze a newly run primary case before a separately generated return replay."""
    source, dest = Path(source), Path(dest)
    if source.resolve()==dest.resolve():
        raise ValueError("The snapshot needs a separate directory")
    cfg=json.loads((source/"conditions.json").read_text())
    log=(source/"case.log").read_text(encoding="latin1")
    match=re.search(rf"(?m)^end_time\s*=\s*({NUMBER})",log)
    if not match or "doAnalyses: TRAN:" not in log or "simulation(s) aborted" not in log:
        raise ValueError("Original native input did not report an interrupted transient")
    end=float(match[1])
    if not (cfg["line_V"]==40 and cfg["board_sha256"]==board and LIMIT_S<end<cfg["end_s"]
            and cfg["case_sha256"]==digest(source/"case.cir")
            and cfg["reference_lib_sha256"]==digest(source/"reference.lib")):
        raise ValueError("The native case, time window and board cannot be certified")
    dest.mkdir(parents=True,exist_ok=True)
    names=("case.cir","case.log","reference.lib","conditions.json","bridge_current_adaptive.dat","event_uniform.dat",".spiceinit","spice.rc")
    hashes={n:digest(source/n) for n in names}
    for n,h in hashes.items():
        target=dest/n
        if target.is_file() and digest(target)!=h:
            raise ValueError(f"A different native snapshot already exists at {target}")
        if not target.is_file():
            shutil.copyfile(source/n,target)
    receipt={"board_sha256":board,"line_V":40,"end_s":end,"valid_pre_event_endpoint_s":LIMIT_S,
             "intended_end_s":cfg["end_s"],"files":hashes}
    path=dest/"source_receipt.json"
    if path.exists() and json.loads(path.read_text())!=receipt:
        raise ValueError("A different capture receipt already exists")
    if not path.exists():
        path.write_text(json.dumps(receipt,indent=2))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ("source","board","out"):
        p.add_argument("--"+opt,type=Path,required=True)
    p.add_argument("--capture-to",type=Path,help="Freeze a new interrupted native run before scoring its original full-load window")
    a=p.parse_args()
    board=digest(a.board)
    if a.capture_to:
        snapshot_interrupted_source(a.source,a.capture_to,board)
    row, windows, provenance = completed_native_windows(a.capture_to or a.source,board,check_waveforms=True)
    a.out.mkdir(parents=True,exist_ok=True)
    write_rows(a.out/"pre_event_result.csv",[row])
    write_rows(a.out/"complete_measurement_windows.csv",windows)
    (a.out/"scope.json").write_text(json.dumps(provenance,indent=2))
    print(json.dumps(provenance,indent=2))
