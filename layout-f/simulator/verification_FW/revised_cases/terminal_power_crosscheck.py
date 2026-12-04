"""Compare long-run J1 and J2 terminal powers with a separately sourced J7 estimate."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

from read_regulation_window import read_regulation_window
from loss_budget import BYPASS_DRIVE_A, NOMINAL_J7_V, SUPPORT_A, j7_budget


def read_table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(v, regulated, power, energy, board, pre_event_40=None):
    folder = regulated / str(v)
    row, evidence = read_regulation_window(folder, board, pre_event_40)
    conditions = json.loads((folder / "conditions.json").read_text())
    if conditions["opening_s"] < 0.040 or conditions["line_V"] != v:
        raise ValueError(f"{v} V regulated run has a different load or measurement window")
    deck = (folder / "case.cir").read_text(encoding="latin1")
    expected = [
        "let ep_j1boardw=v(connector)*i(lsource)",
        "let ep_j2w=5*v(out)",
        "meas tran eng_connector_w avg ep_j1boardw from=39.9m to=40m",
        "meas tran eng_output_w avg ep_j2w from=39.9m to=40m",
    ]
    if any(line not in deck for line in expected):
        raise ValueError(f"{v} V port probes or their observation windows changed")
    if not re.search(r"(?im)^Vreference\s+s0\s+0\s+0\s*$", deck):
        raise ValueError("Check J2 reference for the power probe")

    components = power / str(v)
    config = json.loads((components / "conditions.json").read_text())
    measured = json.loads((components / "metrics.json").read_text())
    power_hash = digest(components / "case.cir")
    if not (power_hash == config["deck_sha256"] == energy["parent_sha256"]
            and board == config["parent_or_routed_board"] == energy["PCB"]
            and measured["end_time"] >= 0.00079999):
        raise ValueError(f"{v} V detail and energy-source fingerprints do not match")
    j1 = float(row["eng_connector_w"])
    j2 = float(row["eng_output_w"])
    gate = float(measured["eng_bridge_gate_driver_j7_w"])
    if abs(gate - float(energy["J7_driver_W"])) > 0.0001:
        raise ValueError("Detailed gate power differs on the storage replay")
    # 62 mA is the group's retained support budget after removing the old
    # relay LED and the bridge-driver/gate allowances. RA9 and RA10 use
    # modeled controller output sources, separate from the driver source.
    logic = float(energy["logic_output_pulldowns_A"])
    rail = NOMINAL_J7_V
    j7 = j7_budget(gate, logic)
    rail_current = j7 / rail
    pullup = float(row["primary_pullup_a"])
    total = j1 + j7
    return dict(
        input_V=v, board_sha256=board, measured_regulation=evidence, full_load_case_end_s=float(row["end_time"]),
        regulated_deck_sha256=digest(folder / "case.cir"), detailed_deck_sha256=power_hash,
        regulated_window_ms="39.9–40.0", detailed_gate_window_ms="0.7–0.8",
        regulated_J1_mean_V_39_to_40ms=float(row["mean_j1"]),
        regulated_J2_mean_V_39p9_to_40ms=j2 / 5,
        regulated_J1_connector_W=j1, regulated_J2_delivered_W=j2,
        regulated_external_source_W=float(row["eng_j1_source_w"]),
        source_minus_board_W=float(row["eng_j1_source_w"]) - j1,
        detailed_J7_gate_driver_W=gate, detailed_logic_pulldowns_A=logic,
        assumed_J7_V=rail, estimated_retained_support_A=SUPPORT_A,
        estimated_bypass_input_A=BYPASS_DRIVE_A, estimated_J7_A=rail_current, estimated_J7_W=j7,
        nominal_200mA_headroom_A=0.2 - rail_current,
        mixed_model_J1_plus_J7_W=total, mixed_model_input_minus_output_W=total - j2,
        mixed_model_port_efficiency_pct=100 * j2 / total,
        modeled_UF2_LED_mean_A_39_to_40ms=float(row["secondary_if_a"]),
        modeled_RF3_total_mean_A_39_to_40ms=float(row["secondary_rf3_a"]),
        modeled_UF2_Vce_min_V_39_to_40ms=float(row["settled_cmd_min"]),
        modeled_UF2_Vce_max_V_39_to_40ms=float(row["settled_cmd_max"]),
        modeled_Vref5_pullup_A=pullup, modeled_Vref5_pullup_W=float(row["primary_ref5_pullup_w"]),
        alternative_incremental_J7_W_if_pullup_excluded_from_support=rail * pullup,
        alternative_200mA_headroom_A_if_pullup_excluded=0.2 - rail_current - pullup,
        alternative_port_efficiency_pct_if_pullup_excluded=100 * j2 / (total + rail * pullup),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("regulated", "power", "energy", "params", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--lines", nargs="+", type=int, default=(40, 50, 60))
    parser.add_argument("--pre-event-40",type=Path,help="Original 40 V source and receipt covering the full-load window")
    args = parser.parse_args()
    board = json.loads(args.params.read_text(encoding="utf-8-sig"))["board_sha256"]
    energy = {int(r["input_V"]): r for r in read_table(args.energy)}
    rows = [summarize(v, args.regulated, args.power, energy[v], board, args.pre_event_40) for v in args.lines]
    args.out.mkdir(exist_ok=True, parents=True)
    with (args.out / "regulated_terminal_crosscheck.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
