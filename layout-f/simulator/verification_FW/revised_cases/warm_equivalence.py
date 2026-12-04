"""Verify identical native SPICE inputs across two PCB revisions and retain measured-run provenance."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil


def sha(data):
    return hashlib.sha256(data).hexdigest()


def circuits(folder, name="case.cir"):
    data=(folder/name).read_bytes()
    # SPICE ignores the title and full comment lines. Keep every byte of
    # each nonblank, executable line, including source values, ICs and probes.
    lines=[line for line in data.splitlines()[1:] if line.strip() and not line.lstrip().startswith(b"*")]
    executable=b"\n".join(lines)+b"\n"
    deps={}
    def scan(raw):
        for line in raw.splitlines():
            match=re.match(rb'^\s*\.(include|inc|lib)\s+("[^"]+"|\S+)',line,flags=re.I)
            if not match:continue
            name=match[2].strip(b'"').decode("latin1")
            lib=folder/name
            if not lib.is_file():
                raise ValueError(f"{folder} has an unresolved SPICE dependency {name}")
            if name in deps:continue
            content=lib.read_bytes();deps[name]=sha(content);scan(content)
    scan(executable)
    for key in ("spice.rc",".spiceinit"):
        deps[key]=sha((folder/key).read_bytes())
    return sha(data),sha(executable),deps


def verify_result(folder,row,expected_board_sha256):
    """Verify native, electrically equivalent, or explicitly matched overlapping return evidence."""
    folder=Path(folder)
    cfg=json.loads((folder/"conditions.json").read_text())
    if cfg["board_sha256"]!=expected_board_sha256:
        raise ValueError(f"{folder} was not generated from the requested PCB")
    deck=folder/"case.cir";reference=folder/"reference.lib"
    raw=deck.read_bytes();ref=reference.read_bytes()
    if expected_board_sha256.encode() not in raw:
        raise ValueError(f"{folder} lacks its exact board witness")
    if row.get("return_evidence_method") in ("matched_native_replay","reconstructed_state_replay","observed_return_only"):
        record=json.loads((folder/"return_replay_receipt.json").read_text())
        proof=json.loads((folder/"return_replay/overlap_result.json").read_text())
        with (folder/"result.csv").open(encoding="utf-8-sig") as file:
            serialized=next(csv.DictReader(file))
        if any(row.get(k)!=v for k,v in serialized.items()):
            raise ValueError(f"{folder} has modified original or replay values")
        if record["method"]=="observed_return_only" and (row["recovered_ms"]!="" or proof["native_recovery_ms"] is not None
                or proof["complete_return_observation"] or float(row["observed_return_latch_max_V"])!=record["maximum_observed_return_latch_V"]
                or proof["absolute_native_end_s"]!=record["qualified_event_end_s"]
                or proof["publication_scope"]!="observed_return_only"):
            raise ValueError(f"{folder} misstates the observed-only scope")
        if (record["board_sha256"]!=expected_board_sha256 or record["method"]!=row["return_evidence_method"] or not proof["overlap_accepted"] or
                record["result_csv_sha256"]!=sha((folder/"result.csv").read_bytes()) or
                row["case_sha256"]!=sha(raw) or row["reference_lib_sha256"]!=sha(ref) or
                abs(record["primary_actual_end_s"]-float(row["end_time"]))>1e-12 or
                abs(record["qualified_event_end_s"]-float(row["qualified_event_end_s"]))>1e-12 or
                record["primary_actual_end_s"]<cfg["restoration_s"] or
                record["qualified_event_end_s"]<=record["primary_actual_end_s"] or
                abs(record["replay_actual_end_s"]+record["original_epoch_offset_s"]-record["qualified_event_end_s"])>1e-12):
            raise ValueError(f"{folder} has inconsistent primary and return-replay records")
        for name,value in record["files_sha256"].items():
            if sha((folder/name).read_bytes())!=value:raise ValueError(f"Unmatched measured return artefact: {name}")
        return record["method"]
    if not row.get("evidence_method"):
        if row.get("board_sha256",expected_board_sha256)!=expected_board_sha256:
            raise ValueError(f"{folder} belongs to another PCB")
        if row.get("simulation_sha256")==sha(raw+ref):
            return "native"
        if row.get("case_sha256")==sha(raw) and row.get("reference_lib_sha256")==sha(ref):
            return "native"
        raise ValueError(f"{folder} has an unmatched native circuit or library")
    record=json.loads((folder/"electrical_equivalence.json").read_text())
    prior=folder/"source_measured_case.cir"
    measured=folder/"source_measured_result.csv"
    _,expr1,deps1=circuits(folder,prior.name);_,expr2,deps2=circuits(folder)
    oldsha=sha(prior.read_bytes())
    if not (record.get("measurements_transferred") and record["assessed_board_sha256"]==expected_board_sha256
            and row["assessed_board_sha256"]==expected_board_sha256 and row["measured_board_sha256"]==record["measured_board_sha256"]
            and row["measured_board_sha256"].encode() in prior.read_bytes()
            and row["measured_case_sha256"]==record["source_deck_sha256"]==oldsha
            and record["assessed_deck_sha256"]==sha(raw)
            and record["identical_executable_lines_sha256"]==expr1==expr2
            and record["identical_included_files_sha256"]==deps1==deps2
            and record["source_reference_lib_sha256"]==record["assessed_reference_lib_sha256"]==sha(ref)
            and record["source_measurements_sha256"]==sha(measured.read_bytes())
            and record["source_simulation_sha256"]==sha(prior.read_bytes()+ref)):
        raise ValueError(f"{folder} failed its executable equivalence check")
    with measured.open(encoding="utf-8-sig") as file:
        original=next(csv.DictReader(file))
    if original.get("simulation_sha256"):
        if original["simulation_sha256"]!=record["source_simulation_sha256"]:
            raise ValueError(f"{folder} has an unrelated source measurement")
    elif original.get("case_sha256"):
        if original["case_sha256"]!=oldsha or original.get("reference_lib_sha256")!=sha(ref):
            raise ValueError(f"{folder} has unrelated source conditions")
    else:
        launch=folder/"source_launch_receipt.json"
        if (not launch.is_file() or sha(launch.read_bytes())!=record.get("source_launch_receipt_sha256")
                or json.loads(launch.read_text()).get("simulation_sha256")!=record["source_simulation_sha256"]):
            raise ValueError(f"{folder} lacks the original simulation launch fingerprint")
    if any(row.get(k)!=v for k,v in original.items()):
        raise ValueError(f"{folder} has modified native measurements")
    for fn,digest in record["transferred_native_outputs_sha256"].items():
        if sha((folder/fn).read_bytes())!=digest:
            raise ValueError(f"{folder}/{fn} differs from its original run")
    return "equivalent"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("source","target","ngspice"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--adopt",action="store_true",help="Copy completed measurements only after equivalence and completion checks")
    p.add_argument("--launch-receipt",type=Path,help="Checked startup fingerprint for an older runner missing a result receipt")
    a=p.parse_args()
    source,target=a.source.resolve(),a.target.resolve()
    if source==target:raise ValueError("Supply the two distinct revision directories")
    cfg1=json.loads((source/"conditions.json").read_text());cfg2=json.loads((target/"conditions.json").read_text())
    deck1,expr1,dep1=circuits(source);deck2,expr2,dep2=circuits(target)
    if expr1!=expr2 or dep1!=dep2:
        raise ValueError(f"Executable statements or includes differ: {source} versus {target}")
    a1,a2=cfg1["board_sha256"],cfg2["board_sha256"]
    if a1==a2:raise ValueError("These are not different PCB revisions")
    base=dict(measured_board_sha256=a1,assessed_board_sha256=a2,source_deck_sha256=deck1,
              assessed_deck_sha256=deck2,identical_executable_lines_sha256=expr1,
              source_reference_lib_sha256=dep1["reference.lib"],assessed_reference_lib_sha256=dep2["reference.lib"],
              identical_included_files_sha256=dep2,ngspice_binary_sha256=sha(a.ngspice.read_bytes()))
    record=target/"electrical_equivalence.json"
    if not a.adopt:
        if record.exists() and json.loads(record.read_text()).get("measurements_transferred"):
            with (target/"result.csv").open(encoding="utf-8-sig") as file:
                verify_result(target,next(csv.DictReader(file)),a2)
            return
        base["measurements_transferred"]=False
        record.write_text(json.dumps(base,indent=2))
        print("Identical native input statements and dependencies",expr1)
        return
    with (source/"result.csv").open(encoding="utf-8-sig") as file:
        row=next(csv.DictReader(file))
    expected=sha((source/"case.cir").read_bytes()+(source/"reference.lib").read_bytes())
    if "simulation_sha256" in row:
        if row["simulation_sha256"]!=expected:raise ValueError("Source result hashes differ")
    elif "case_sha256" in row:
        if row["case_sha256"]!=deck1 or row["reference_lib_sha256"]!=dep1["reference.lib"]:
            raise ValueError("Source result hashes differ")
    elif not a.launch_receipt or json.loads(a.launch_receipt.read_text()).get("simulation_sha256")!=expected:
        raise ValueError("Source result lacks a matching circuit and model fingerprint")
    nominal="end_s" in cfg1
    tstop=cfg1["end_s"] if nominal else cfg1["end_ms"]*.001
    end=float(row["end_time"] if nominal else row["last"])
    if end<tstop-1e-8:raise ValueError("Source transient truncated")
    outputs=["case.log","event_trace.csv","bridge_current_adaptive.csv"] if nominal else ["case.log","pilot.dat"]
    log=(source/"case.log").read_text(encoding="latin1")
    if re.search(r"aborted|fatal error|doAnalyses:.*timestep",log,re.I):raise ValueError("Source run aborted")
    filehashes={name:sha((source/name).read_bytes()) for name in outputs}
    outrow=dict(row)
    outrow.update(measured_board_sha256=a1,assessed_board_sha256=a2,measured_case_sha256=deck1,
                  evidence_method="Measured native run; identical executable statements and included models")
    result=target/"result.csv"
    if result.exists():
        with result.open(encoding="utf-8-sig") as f:prior=next(csv.DictReader(f))
        if prior!=outrow:raise ValueError(f"Target already contains a different completed result: {result}")
    for name in outputs:
        dest=target/name
        if dest.exists() and sha(dest.read_bytes())!=filehashes[name]:
            raise ValueError(f"Target already contains a different waveform or log: {dest}")
    for name in outputs:shutil.copyfile(source/name,target/name)
    shutil.copyfile(source/"result.csv",target/"source_measured_result.csv")
    shutil.copyfile(source/"case.cir",target/"source_measured_case.cir")
    if a.launch_receipt:
        shutil.copyfile(a.launch_receipt,target/"source_launch_receipt.json")
        base["source_launch_receipt_sha256"]=sha(a.launch_receipt.read_bytes())
    with result.open("w",newline="",encoding="utf-8") as file:
        w=csv.DictWriter(file,outrow);w.writeheader();w.writerow(outrow)
    base.update(measurements_transferred=True,measurement_end_s=end,source_simulation_sha256=expected,
                source_measurements_sha256=sha((source/"result.csv").read_bytes()),
                transferred_native_outputs_sha256=filehashes)
    record.write_text(json.dumps(base,indent=2))
    verify_result(target,outrow,a2)
    print("Verified and transferred native outputs",source.name,expr1)


if __name__=="__main__":main()
