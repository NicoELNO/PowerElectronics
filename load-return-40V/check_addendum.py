"""Verify the extracted files or rerun the released switched deck in a new directory."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parent


def verify():
    manifest = ROOT / "SHA256.csv"
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        path = ROOT / row["relative_path"]
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != row["sha256"] or path.stat().st_size != int(row["bytes"]):
            raise ValueError(f"Incorrect packaged file: {row['relative_path']}")
    print(f"Verified {len(rows)} files.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", help="Path to ngspice 47; enables a fresh native run")
    parser.add_argument("--out", type=Path, help="New directory for the independent run")
    parser.add_argument("--case", choices=["reference", "replicate"], default="reference")
    args = parser.parse_args()
    verify()
    if not args.ngspice:
        if args.out:
            parser.error("--out is used with --ngspice")
        return
    if not args.out:
        parser.error("Choose a new --out directory for the re-run")
    exe = Path(shutil.which(args.ngspice) or args.ngspice).resolve()
    if not exe.is_file():
        parser.error("The ngspice executable was not found")
    source = ROOT / ("native" if args.case == "reference" else "replicate/native")
    if not (source / "case.cir").is_file():
        parser.error("The selected case was not included in this addendum")
    target = args.out.resolve()
    target.mkdir(parents=True, exist_ok=False)
    for member in ("case.cir", "reference.lib", "spice.rc", ".spiceinit", "conditions.json"):
        shutil.copy2(source / member, target / member)
    # This was the system spinit format on the machine that produced the evidence.
    for member in (".spiceinit", "spice.rc"):
        with (target / member).open("a", encoding="ascii") as stream:
            stream.write("\nset filetype=ascii\n")
    result = subprocess.run([str(exe), "-b", "-r", "native.raw", "-o", "case.log", "case.cir"], cwd=target,
                            env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1"))
    print("Native run exit code:", result.returncode)
    log = (target / "case.log").read_text(encoding="latin1")
    for line in log.splitlines():
        if "timestep too small" in line.lower() or "aborted" in line.lower() or "end_time =" in line:
            print(line)
    print("Use the last complete adaptive sample in native.raw when interpreting the output.")
    if result.returncode:
        raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
