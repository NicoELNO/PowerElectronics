"""Recalculate the Table 6.1 port matrices from the saved KiCad polygon export."""
import argparse
import csv
import hashlib
import importlib
import json
from pathlib import Path
import sys
import time

from table61 import PATHS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", choices=["E", "F"])
    parser.add_argument("mesh", choices=["dc_mesh", "edge_mesh"])
    parser.add_argument("--geometry", type=Path, help="custom KiCad polygon export")
    parser.add_argument("--out", type=Path, default=Path("rebuilt"))
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    pitch, iters = (0.28, 0) if args.mesh == "dc_mesh" else (0.25, 6)
    sys.path.insert(0, str(base / "solver" / args.board))
    solver = importlib.import_module({"F": "field_mesh", "E": "mesh4"}[args.board])
    # Each port has its own independent unit-current solution. Keep all net
    # geometries (including their effect on the grid bounds) and solve just the
    # ports that enter the 2-by-7 loop projection.
    wanted = {p for path in PATHS.values() for p in path}
    for net, terminals in solver.PORTS.items():
        solver.PORTS[net] = [port for port in terminals if port[0] in wanted]
    solver.keys = [port[0] for ports in solver.PORTS.values() for port in ports]
    assert set(solver.keys) == wanted
    started = time.monotonic()
    geometry = args.geometry or base / "geometry" / (args.board + ".json.gz")
    model = solver.Model(geometry, pitch, .75)
    board_path = base / "boards" / args.board / "Group15_FullBridge.kicad_pcb"
    if model.sha != hashlib.sha256(board_path.read_bytes()).hexdigest():
        raise ValueError(f"{geometry} does not match {board_path}")
    print(f"{args.board} {args.mesh}: {model.j.shape[1]} edges, {len(solver.keys)} port excitations", flush=True)
    inductance, residuals = model.calculate(iters)
    output = args.out / args.board / args.mesh
    output.mkdir(parents=True, exist_ok=True)
    with (output / "partial_nH.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["port", *solver.keys])
        for key, row in zip(solver.keys, inductance):
            writer.writerow([key, *(f"{value:.9f}" for value in row)])
    manifest = dict(board_sha256=model.sha, pitch_mm=pitch, contact_fraction=.75,
                    energy_iterations=iters, edge_count=model.j.shape[1],
                    relative_residual=dict(zip(solver.keys, residuals)),
                    seconds=round(time.monotonic()-started, 2))
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"Finished in {manifest['seconds']} s. Wrote {output}.")


if __name__ == "__main__":
    main()
