"""Restore the original large ngspice captures to their released paths."""
import argparse
import csv
import hashlib
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "layout-f" / "results"
ARCHIVE = "Group15_Layout_F_Final_Routed_Verification.zip"
URL = f"https://github.com/NicoELNO/PowerElectronics/releases/download/layout-f-fw8/{ARCHIVE}"
SHA256 = "35b0bf2ba174a5f725af623ee5755c5866dd043904f2047027446adc69877831"


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def restore(archive):
    if file_hash(archive) != SHA256:
        raise ValueError(f"{archive.name} differs from the original release.")
    missing = 0
    with ZipFile(archive) as source, (RESULTS / "fingerprints.csv").open(
        encoding="utf-8-sig", newline=""
    ) as manifest:
        for record in csv.DictReader(manifest):
            relative = record["relative_file"]
            target = (RESULTS / relative).resolve()
            if not target.is_relative_to(RESULTS):
                raise ValueError(f"Unexpected result path: {relative}")
            if target.exists():
                if file_hash(target) != record["sha256"]:
                    raise ValueError(f"Local file differs from its capture: {relative}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent) as temp:
                staged = Path(temp) / "capture"
                with source.open("results/" + relative) as data, staged.open("wb") as out:
                    shutil.copyfileobj(data, out)
                if file_hash(staged) != record["sha256"]:
                    raise ValueError(f"Archive capture failed verification: {relative}")
                staged.replace(target)
            missing += 1
    print(f"Restored {missing} missing files. All captured results match their recorded SHA-256.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Use a previously downloaded verification ZIP.")
    args = parser.parse_args()
    if args.archive is not None:
        restore(args.archive)
        return
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / ARCHIVE
        print(f"Downloading {ARCHIVE} (263 MB)...", flush=True)
        with urlopen(URL, timeout=120) as data, archive.open("wb") as out:
            shutil.copyfileobj(data, out)
        restore(archive)


if __name__ == "__main__":
    main()
