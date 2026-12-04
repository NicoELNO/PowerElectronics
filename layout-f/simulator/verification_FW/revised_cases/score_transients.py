"""Summarize switched 5 A load disturbances and 1.20 ohm overloads for one PCB."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from warm_equivalence import verify_result

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "optical_nonlinearity"))
from plot_load_cases import load, plot


def write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)


def outcome(folder, board):
    cfg = json.loads((folder / "conditions.json").read_text())
    with (folder / "result.csv").open(encoding="utf-8-sig") as file:
        result = next(csv.DictReader(file))
    verify_result(folder,result,board)
    return cfg, result


def score_load(tests, board):
    rows = []
    for group in ("regulation", "upper-load"):
        root = tests / group
        nominal = group == "regulation"
        for line in (40, 50, 60):
            folder = root / str(line)
            cfg, metrics = outcome(folder, board)
            t, v, latch, opening, restoration, _, base, peak, minimum, recovery, population = load(root, line)
            window = t >= restoration
            late = t >= t[-1] - .0001
            method = metrics.get("return_evidence_method") or "continuous_native"
            replay = method in ("matched_native_replay","reconstructed_state_replay","observed_return_only")
            target_end = float(metrics["qualified_event_end_s"]) if replay else restoration + .020
            if abs(restoration - opening - .004) > 1e-8 or t[-1] < target_end - 10e-6:
                raise ValueError(f"{folder} does not cover the full disturbance")
            if replay and method!="observed_return_only" and (not recovery or t[-1] - restoration < float(recovery)*.001 + .0000995):
                raise ValueError(f"{folder} does not observe the return crossing and its 100 µs dwell")
            if method=="observed_return_only" and (line!=40 or not nominal or recovery or not (folder/"return_replay_receipt.json").is_file()):
                raise ValueError("A partial return requires a source receipt and an explicitly open settling result.")
            latch_peak = float(metrics["return_latch_max"] if nominal else metrics["latch"])
            drift = float(metrics["drift_mV"])
            dc = cfg["initial_dc" if nominal else "initial_DC"]["J2_DC_V"]
            lower_start = None
            if not nominal:
                sampled = v[(t >= opening - .00055) & (t < opening)]
                lower_start = min(float(np.min(sampled)), base - abs(drift) * .001 - abs(base-dc))
            return_peak = float(np.max(v[window]))
            rows.append(dict(board_sha256=board, input_V=line, population=population,
                warm_ms=opening*1e3, open_ms=(restoration-opening)*1e3, restored_observation_ms=(t[-1]-restoration)*1e3,
                return_evidence_method=method,
                pre_release_V=base, initial_dc_V=dc, pre_release_drift_mV=drift,
                pre_release_minus_initial_dc_mV=(base-dc)*1000,
                upper_corner_start_for_sensitivity_V=lower_start,
                upper_corner_rise_headroom_with_start_allowance_mV=None if lower_start is None else 360-(peak-lower_start)*1000,
                settled_release_start=abs(drift)<=1 and abs(base-dc)<=.005, rise_mV=(peak-base)*1000,
                rise_margin_mV=360-(peak-base)*1000, absolute_peak_V=peak, absolute_margin_mV=(12.36-peak)*1000,
                return_min_V=minimum, return_max_sampled_V=return_peak,
                return_max_sample_interval_ns=np.max(np.diff(t))*1e9, recovery_to_11p88_12p12_ms=recovery,
                minimum_dwell_us=100, final_100us_mean_V=float(np.mean(v[late])),
                outside_recovery_band_after_8ms=bool(np.any((v[t>=restoration+.008]<11.88)|(v[t>=restoration+.008]>12.12))),
                maximum_latch_V=max(latch_peak,float(np.max(latch))), latch_clear=metrics["latch_clear"],
                rise_pass=peak-base<=.360, absolute_pass=peak<=12.360, RF1_ohm=38000, RP1_ohm=cfg.get("RP1",cfg.get("RP1_ohm"))))
    return rows


def score_overload(tests, out, board):
    rows = []
    fig, axes = plt.subplots(3, 2, figsize=(9.0, 6.4), sharex="row", layout="constrained")
    for line, (current_ax, signal_ax) in zip((40,50,60), axes, strict=True):
        folder = tests / "protection" / "overload" / str(line)
        cfg, metrics = outcome(folder, board)
        def val(name):
            return float(metrics[name])
        cmp_at, latched, blocked = map(val, ("comparator_at","latch_at","block_at"))
        fault_onset = 0.005
        if min(cmp_at,latched,blocked) < fault_onset or val("last") < blocked:
            raise ValueError(f"{line} V protection chronology incomplete")
        payload = np.loadtxt(folder/"fw_fault_native.dat")
        # A brief guard crossing may precede the crossing that actually sustains the latch.
        # Retain the entire measured sequence, including gate removal at the low line.
        threshold = float(re.search(r"(?im)^meas tran comparator_at WHEN v\(guarded\)=([\d.eE+-]+)",
                                    (folder/"case.cir").read_text(encoding="latin1"))[1])
        guard = payload[:,3]
        up = np.flatnonzero((guard[:-1] < threshold)&(guard[1:] >= threshold))
        crossing_t = payload[up,0] + (threshold-guard[up])*(
            payload[up+1,0]-payload[up,0])/(guard[up+1]-guard[up])
        crossing_t = crossing_t[(crossing_t>=fault_onset)&(crossing_t<=latched+5e-9)]
        if not len(crossing_t) or abs(crossing_t[0]-cmp_at)>10e-9:
            raise ValueError(f"{line} V native guard crossings disagree with the transient measurements")
        window_end = max(cmp_at+3e-6,blocked+1e-6)
        wave = payload[(payload[:,0] >= cmp_at-3e-6)&(payload[:,0] <= window_end)]
        np.savetxt(out / f"overload_{line}V_native_window.csv", wave, delimiter=",", fmt="%.12g",
                   header="time_s,primary_shunt_A,choke_A,guarded_comparator_input_V,latch_V", comments="")
        t = 1e6*(wave[:,0]-cmp_at)
        current_ax.plot(t, wave[:,1], color="#155c78", lw=1.1, label="Primary")
        current_ax.plot(t, wave[:,2], color="#994e26", lw=1.1, label="Output choke")
        current_ax.axhline(8.5,color="#9b3233",ls="--",lw=.8,label="8.50 A")
        current_ax.set_ylabel(f"{line} V input · A")
        signal_ax.plot(t, wave[:,3],color="#155c78",lw=1.1,label="Comparator input")
        signal_ax.plot(t, wave[:,4],color="#794f8f",lw=1.1,label="Latch")
        signal_ax.axvline((blocked-cmp_at)*1e6,color="#703f35",lw=.75,ls="--",label="Gate block")
        signal_ax.set_ylabel("Voltage (V)")
        for ax in (current_ax, signal_ax):
            ax.axvline(0,color="#626b70",ls=":",lw=.75)
            ax.spines[["top","right"]].set_visible(False)
            ax.grid(axis="y",alpha=.22)
        rows.append(dict(board_sha256=board,input_V=line,load_step_ohm=1.20,fully_applied_us=1.,
            pre_fault_J2_mean_V=val("base_voltage"),pre_fault_latch_V=val("base_fault"),
            comparator_from_fault_us=(cmp_at-fault_onset)*1e6,latch_from_fault_us=(latched-fault_onset)*1e6,
            guard_threshold_V=threshold,guard_rises_before_latch=len(crossing_t),
            last_guard_rise_from_fault_us=(crossing_t[-1]-fault_onset)*1e6,
            ns_last_guard_rise_to_latch=(latched-crossing_t[-1])*1e9,
            gate_block_from_fault_us=(blocked-fault_onset)*1e6,choke_at_comparator_A=val("choke_at_comparator"),
            choke_at_latch_A=val("choke_at_latch"),max_choke_before_latch_A=val("peak_before_latch"),
            margin_at_latch_A=8.50-val("peak_before_latch"),max_choke_before_gate_block_A=val("peak_before_block"),
            margin_at_gate_block_A=8.50-val("peak_before_block"),peak_entire_event_A=val("event_current"),
            margin_entire_event_A=8.50-val("event_current"),maximum_latch_V=val("event_fault"),
            native_end_ms=val("last")*1e3,RF1_ohm=cfg["RF1_ohm"],RP1_ohm=cfg["RP1_ohm"],
            trip_pass=val("base_fault")<2.5 and val("event_fault")>=2.5 and val("peak_before_latch")<8.50))
    axes[0,0].legend(fontsize=8,frameon=False,ncol=3,loc="best")
    axes[0,1].legend(fontsize=8,frameon=False,ncol=2,loc="best")
    for ax in axes[-1]:
        ax.set_xlabel("Time from first comparator crossing (µs)")
    fig.suptitle(f"Layout F · PCB {board[:12]} · 5 A to 1.20 Ω in 1 µs\nWeak 4N35 · high reference · hot assist MOSFETs",fontsize=11)
    fig.savefig(out/"overload.png",dpi=200)
    plt.close(fig)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tests",required=True,type=Path)
    p.add_argument("--board",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a = p.parse_args()
    board = hashlib.sha256(a.board.read_bytes()).hexdigest()
    a.out.mkdir(parents=True,exist_ok=True)
    write_rows(a.out/"load_events.csv",score_load(a.tests,board))
    for group in ("regulation", "upper-load"):
        plot(a.tests/group,a.out/f"{group}_load_events.png","Revised Layout F",(40,50,60))
    write_rows(a.out/"overload.csv",score_overload(a.tests,a.out,board))


if __name__ == "__main__":
    main()
