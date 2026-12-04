"""Rebuild both table meshes for each board, then print Table 6.1."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from table61 import read_projection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kicad-python", type=Path, help="KiCad 10.0.7 Python interpreter with pcbnew; regenerate both filled-copper exports")
    parser.add_argument("--out", type=Path, default=Path("rebuilt"), help="directory for generated results")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    output = args.out.resolve()
    environment = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")
    for board in ("E", "F"):
        geometry = base / "geometry" / f"{board}.json.gz"
        if args.kicad_python:
            geometry = output / "geometry" / f"{board}.json.gz"
            geometry.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([args.kicad_python, base / "solver" / board / "native_geometry.py",
                            base / "boards" / board / "Group15_FullBridge.kicad_pcb", geometry], check=True)
        for mesh in ("dc_mesh", "edge_mesh"):
            subprocess.run([sys.executable, base / "mesh_table.py", board, mesh, "--geometry", geometry,
                            "--out", output], check=True, env=environment)
    subprocess.run([sys.executable, base / "table61.py", "--matrices", output], check=True)
    maximum_error = 0.0
    for board in ("E", "F"):
        pcb = base / "boards" / board / "Group15_FullBridge.kicad_pcb"
        for mesh in ("dc_mesh", "edge_mesh"):
            reference = read_projection(pcb, base / "released" / board / mesh)
            replay = read_projection(pcb, output / board / mesh)
            for path, target in reference.items():
                maximum_error = max(maximum_error, abs(replay[path] - target))
                if round(replay[path], 1) != round(target, 1):
                    raise ValueError(f"{board} {mesh} {path}: {replay[path]:.6f} nH "
                                     f"does not reproduce {target:.6f} nH at table precision")
    print(f"All eight inductances reproduce Table 6.1 to 0.1 nH; "
          f"largest absolute change from the released matrices: {maximum_error:.6g} nH.")


if __name__ == "__main__":
    main()
