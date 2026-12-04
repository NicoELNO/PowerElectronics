"""Verify that the forced-switching receipt accepts only its exact inputs and completed output."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sys
import tempfile


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("bridge","forced","ngspice","out"):
        p.add_argument("--"+arg,type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0,str(a.bridge.resolve()))
    from stress_cache import case_inputs, execution_programs, reuse
    witness=next(iter(sorted(a.forced.rglob("replay_receipt.json"))))
    expected=json.loads(witness.read_bytes())
    with tempfile.TemporaryDirectory() as work:
        folder=Path(work)/"case";folder.mkdir()
        for name in set(expected["input_sha256"]) | set(expected["output_sha256"]) | {"replay_receipt.json"}:
            dest=folder/name;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(witness.parent/name,dest)
        deck=folder/"case.cir";solver=execution_programs(a.ngspice)
        def good():
            return reuse(folder,case_inputs(deck),solver) is not None
        out={"intact_accepted":good()}
        def changed(file, mutate):
            before=file.read_bytes()
            file.write_bytes(mutate(before))
            try:return not good()
            finally:file.write_bytes(before)
        lib=next(folder.glob("*.lib"))
        out["changed_device_model_rejected"]=changed(lib,lambda b:b+b"\n* changed reference\n")
        out["changed_case_rejected"]=changed(deck,lambda b:b+b"\n* changed case\n")
        out["truncated_waveform_rejected"]=changed(folder/"waveform.csv",lambda b:b[:-30])
        out["missing_recovery_row_rejected"]=changed(folder/"recovery_edges.csv",lambda b:b[:b.rfind(b"\n",0,-2)+1])
        def truncate_status(data):
            row=json.loads(data);row[6]=4.9e-6
            return json.dumps(row).encode()
        out["incomplete_end_time_rejected"]=changed(folder/"stress_result.json",truncate_status)
        out["changed_solver_rejected"]=reuse(folder,case_inputs(deck),dict(solver,ngspice_other="different")) is None
        out["restored_accepted"]=good()
        if not all(out.values()):raise ValueError(out)
    audit={"board_sha256":expected["board_sha256"],"fixture":witness.parent.relative_to(a.forced).as_posix(),
           "witness_receipt_sha256":hashlib.sha256(witness.read_bytes()).hexdigest(),"checks":out}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(audit,indent=2))


if __name__=="__main__":
    main()
