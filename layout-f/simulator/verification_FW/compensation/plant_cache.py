"""Capture the routed sampled converter before closing the optical loops.

The original controller is still evaluated for every case by the primary study.
The frequency response and bias below allow other physical compensation networks
to use the same sampled power stage and the same operating point.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
handles = {}


def capture(name, case_index, oscillator, grid, response, bias, row):
    dest = Path(os.environ["GROUP15_PLANT_CACHE"])
    if oscillator not in handles:
        np.save(dest / f"{oscillator}_Hz.npy", grid)
        vector = (dest / f"{oscillator}_plant.c64").open("wb")
        file = (dest / f"{oscillator}_cases.csv").open("w", newline="")
        writer = csv.writer(file)
        writer.writerow(["network", "case_index", "vin", "load", "bias", "ctr",
                         "pole_Hz", "ac_stack", "gain_factor", "lead_tolerance_sign"])
        handles[oscillator] = vector, file, writer
    vector, file, writer = handles[oscillator]
    np.asarray(response, dtype=np.complex64).tofile(vector)
    writer.writerow([name, case_index, row["vin"], row["load"], bias, row["ctr"],
                     row["pole_Hz"], row["ac_stack"], row["gain_factor"], row["lead_tolerance_sign"]])
    if case_index % 25 == 0:
        vector.flush()
        file.flush()


def make_cache(work, ngspice, params=None):
    dest = work / "plant"
    dest.mkdir(parents=True, exist_ok=True)
    master = work / "inputs"
    with zipfile.ZipFile(ROOT / "simulation_FW/source/reference_models.zip") as archive:
        archive.extractall(master)
    (master / ".complete").touch()
    script = master / "layout_e_input_filter_study/control/coupled_loop.py"
    source = script.read_text()
    old = "                        mdl.plant=lambda *unused:(gain,bias,d)"
    assert source.count(old) == 1
    script.write_text(source.replace(old, "                        from plant_cache import capture\n"
            "                        capture(f.name,index,osc,grid,gain,bias,row)\n" + old))
    env = dict(os.environ, GROUP15_PLANT_CACHE=str(dest), OPENBLAS_NUM_THREADS="1",
               OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    env["PYTHONPATH"] = str(HERE) + os.pathsep + env.get("PYTHONPATH", "")
    out = work / "reference"
    out.mkdir(exist_ok=True)
    if params is None:params=ROOT/"simulation_FW/routed.json"
    parameter_digest=hashlib.sha256(params.read_bytes()).hexdigest()
    subprocess.run([sys.executable, str(ROOT / "simulation_FW/studies.py"), "control", "--work",
                    str(work), "--out", str(out), "--ngspice", str(ngspice), "--workers", "1","--params",str(params)],
                   env=env, check=True)
    count = 0
    for osc in (196000, 200000, 204000):
        points = len(np.load(dest / f"{osc}_Hz.npy"))
        with (dest / f"{osc}_cases.csv").open() as f:
            length = len(list(csv.DictReader(f)))
        assert (dest / f"{osc}_plant.c64").stat().st_size == length * points * 8
        count += length
    assert count == 19926, count
    stamp=json.loads(params.read_text(encoding="utf-8-sig"))
    if hashlib.sha256(params.read_bytes()).hexdigest()!=parameter_digest:
        raise RuntimeError("The extracted parameter file changed during the sampled-plant sweep.")
    (dest / "complete.json").write_text(json.dumps({"board_sha256":stamp["board_sha256"],
                                                    "routed_params_sha256":parameter_digest,"cases":count},indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--params",type=Path)
    args = parser.parse_args()
    make_cache(args.work.resolve(), args.ngspice.resolve(),args.params.resolve() if args.params else None)
