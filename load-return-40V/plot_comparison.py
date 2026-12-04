"""Plot the two 40 V runs on the same post-restoration clock."""
import argparse
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("root", type=Path, help="Extracted addendum directory")
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()
sys.path.insert(0, str(args.root / "scoring"))
from score_return import combine


def trace(folder):
    info = json.loads((folder / "scoring/source_provenance.json").read_text())
    with np.load(folder / "scoring/scoring_samples.npz", allow_pickle=False) as archive:
        waves = {key: archive[key] for key in archive}
    _, plant, _ = combine(info, waves, "plant")
    gate_segments, _, _ = combine(info, waves, "gate")
    restore = info["restore_absolute_s"]
    t = (plant[:, 0] - restore) * 1000
    gate = [(s["key"], (w[:, 0] - restore) * 1000, w[:, 1]) for s, w in gate_segments]
    return t, plant[:, 1], plant[:, 2], gate


ref, rep = trace(args.root), trace(args.root / "replicate")
fig, axs = plt.subplots(3, 1, figsize=(9.0, 5.2), sharex=True, gridspec_kw={"height_ratios": [2.4, 1.15, .78]}, layout="constrained")
navy, orange = "#245376", "#B2571A"
axs[0].axhspan(11.88, 12.12, color="#dfede3", label="11.88–12.12 V band")
for source, color, label, style, zorder in ((rep, orange, "Winding-equivalent run", "-", 2),
                                          (ref, navy, "Released model", "--", 3)):
    t, j2, latch, gates = source
    axs[0].plot(t, j2, color=color, ls=style, lw=1.35, label=label, zorder=zorder)
    axs[2].plot(t, latch, color=color, ls=style, lw=1.25, zorder=zorder)
    for key, tg, vgs in gates:
        axs[1].plot(tg, vgs, color=color, ls=style if key=="new_gate" else ":", lw=1.1, zorder=zorder)
end = ref[0][-1]
for a in axs:
    a.axvline(end, color="#626a70", lw=.9, ls=":", zorder=1)
    a.grid(axis="y", color="#dadbda", lw=.55)
    a.spines[["right", "top"]].set_visible(False)
    a.tick_params(labelsize=9)
axs[0].annotate(f"Released model stopped\n{end:.3f} ms", (end, ref[1][-1]), (end + 1.1, 11.59),
                fontsize=8.5, color=navy, arrowprops={"arrowstyle":"-", "color":navy,"lw":.8})
axs[0].set_ylabel("J2 (V)"); axs[0].set_ylim(11.29,12.24)
axs[1].set_ylabel("Clamp VGS (V)"); axs[1].set_ylim(-.6,13.3); axs[1].set_yticks([0,5,10])
axs[2].set_ylabel("Latch (V)"); axs[2].set_ylim(-.5,5.5); axs[2].set_yticks([0,2.5,5])
axs[2].set_xlabel("Time after restoring the 5 A load (ms)"); axs[2].set_xlim(0,20)
axs[2].set_xticks(range(0,21,2))
fig.suptitle("Layout F (FW8)   |   40 V nominal load return", x=.08, ha="left", fontsize=14)
axs[0].set_title("27 °C   ·   28.7 kΩ / 11 nF compensation   ·   RP1 = 37,999.50 Ω", loc="left", fontsize=9)
handles, labels = axs[0].get_legend_handles_labels()
fig.legend(handles, labels, loc="outside lower center", ncols=3, frameon=False, fontsize=9)
args.out.mkdir(parents=True, exist_ok=True)
for suffix in ("png", "pdf"):
    fig.savefig(args.out / f"40V_load_return_comparison.{suffix}", dpi=180)
plt.close(fig)
