"""Reproduce the two board dimensions and eight loop inductances in Table 6.1."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

# Same oriented branch currents as bridge_projection.py in the routed release.
PATHS = {
    "Q1/Q4": ["V1", "X1", "A1", "B4", "X4", "S4", "G1"],
    "Q3/Q2": ["V3", "X3", "B3", "A2", "X2", "S2", "G1"],
}


def outline(board):
    # Both supplied boards describe the chamfered perimeter as 8 gr_line items.
    vertices = []
    for block in re.findall(r"^\t\(gr_line\b.*?^\t\)", board.read_text(), re.M | re.S):
        if '(layer "Edge.Cuts")' in block:
            vertices.extend(tuple(map(float, xy)) for xy in re.findall(
                r"\((?:start|end)\s+([-\d.]+)\s+([-\d.]+)\)", block))
    if len(vertices) != 16:
        raise ValueError(f"Expected eight routed Edge.Cuts segments in {board}")
    x, y = zip(*vertices)
    return max(x) - min(x), max(y) - min(y)


def read_projection(board, directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["board_sha256"] != hashlib.sha256(board.read_bytes()).hexdigest():
        raise ValueError(f"Wrong board revision for {directory}")
    with (directory / "partial_nH.csv").open(newline="") as stream:
        matrix = {row["port"]: row for row in csv.DictReader(stream)}
    # All seven ports are defined in the conduction direction. Keeping the signed
    # off-diagonal entries counts both mutual terms of each pair in p^T L p.
    return {name: sum(float(matrix[i][j]) for i in ports for j in ports)
            for name, ports in PATHS.items()}


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrices", type=Path, default=root / "released")
    opts = parser.parse_args()
    result = {}
    for rev in ("E", "F"):
        board = root / "boards" / rev / "Group15_FullBridge.kicad_pcb"
        width, depth = outline(board)
        result["Outline (mm)", rev] = f"{width:.1f} x {depth:.1f}"
        for mesh, label in [("dc_mesh", "DC"), ("edge_mesh", "Redistributed")]:
            for path, value in read_projection(board, opts.matrices / rev / mesh).items():
                result[f"{label} {path} (nH)", rev] = f"{value:.1f}"
    print(f"{'Quantity':26}{'Layout E':>18}{'Layout F':>18}")
    for label, rev in result:
        if rev == "E":
            print(f"{label:26}{result[label, 'E']:>18}{result[label, 'F']:>18}")


if __name__ == "__main__":
    main()
