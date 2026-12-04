"""Run the signed 40 V, 1.5 A switching pair and score its saved frequency response."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("corner-replay"))
    parser.add_argument("--from-runs", type=Path,
                        help="Folder containing the two already simulated deck directories")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name in ("matched_plus", "matched_minus"):
            target = root / name
            if args.from_runs is None:
                shutil.copytree(HERE / name, target)
                print(f"Running {name}", flush=True)
                try:
                    subprocess.run(["ngspice", "-b", "-o", "run.log", "case.cir"],
                                   cwd=target, check=True, stdout=subprocess.DEVNULL)
                finally:
                    log = target / "run.log"
                    if log.is_file():
                        shutil.copyfile(log, args.out / (name + ".log"))
            else:
                target.mkdir()
                for run_file in ("uniform.dat", "run.log"):
                    shutil.copyfile(args.from_runs / name / run_file, target / run_file)
        subprocess.run([sys.executable, str(HERE / "score.py"), "--root", str(root),
                        "--pairs", "matched"], check=True)
        for name in ("summary_matched.json", "switched_corner_response_matched.csv"):
            shutil.copyfile(root / name, args.out / name)


if __name__ == "__main__":
    main()
