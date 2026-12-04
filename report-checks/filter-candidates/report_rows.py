"""Check the regenerated sweep against the original and print Section 4.7.1."""
import csv
from pathlib import Path

from vendor_crosscheck import MODEL

root = Path(__file__).resolve().parent


def read_sweep(path):
    with path.open(newline="") as stream:
        return {
            (float(row["LuH"]), int(row["C_each_uF"]), int(row["cap_count"]),
             int(row["Vin"]), row["mode"]): row
            for row in csv.DictReader(stream)
        }


reference = read_sweep(root / "reference" / "vendor_check.csv")
replay = read_sweep(root / "vendor_check.csv")
if replay.keys() != reference.keys() or len(replay) != 162:
    raise SystemExit("Expected 162 matching operating point and candidate rows.")
for key, result in replay.items():
    for field, tolerance in (("margin_dB", 1e-6), ("emission_dBuV", 1e-6),
                             ("f_Hz", 1e-6), ("clock_scale", 1e-9)):
        if abs(float(result[field]) - float(reference[key][field])) > tolerance:
            raise SystemExit(f"Reference mismatch in {field} for {key}.")

print("Series L (uH)   Margin (dB)   Limiting tone (kHz)   Hot path (mOhm)")
for L in (4.7, 6.8, 10.0):
    row = replay[L, 10, 3, 60, "stress"]
    print(f"{L:13.1f}   {float(row['margin_dB']):11.2f}"
          f"   {float(row['f_Hz']) / 1000:19.1f}   {1000 * MODEL[L][1]:15.2f}")
