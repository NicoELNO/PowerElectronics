"""Reacquire the three bridge-current spectra from the original filter study archive."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
from emi.screen import F, VIN, spectrum


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Original input_filter_candidates.zip")
    parser.add_argument("--out", type=Path, default=Path("rebuilt_source_rms_A.csv"))
    args = parser.parse_args()
    spectra = []
    with ZipFile(args.archive) as source, TemporaryDirectory() as work:
        for vin in VIN:
            folder = Path(work) / f"bridge_{vin}"
            folder.mkdir()
            for name in ("case.cir", ".spiceinit", "TL431_compliance.lib", "UCC27211_combined.lib"):
                (folder / name).write_bytes(source.read(f"emi/runs/{folder.name}/{name}"))
            process = subprocess.run(["ngspice", "-b", "case.cir"], cwd=folder,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if process.returncode or "Timestep too small" in process.stdout or not (folder / "ports.raw").is_file():
                raise RuntimeError(f"Incomplete {vin} V run\n{process.stdout[-6000:]}")
            rms, _ = spectrum(vin, Path(work))
            spectra.append(rms)
            print(f"{vin} V: {rms[1]:.9f} A rms at 200 kHz", flush=True)
    np.savetxt(args.out, np.column_stack([F, *spectra]), delimiter=",", comments="",
               header="frequency_Hz,V40_A_rms,V50_A_rms,V60_A_rms", fmt="%.17g")


if __name__ == "__main__":
    main()
