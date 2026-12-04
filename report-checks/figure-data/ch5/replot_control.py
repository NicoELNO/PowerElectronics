"""Replot Chapter 5's final nominal return ratios from the released AC samples."""
import argparse
import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

DIRECTORY = Path(__file__).resolve().parent
VOLTAGES = (40, 50, 60)
STYLE = [("#174e70", "-", "o"), ("#af5311", "--", "^"), ("#24764f", "-.", "s")]


def read_csv(name):
    with (DIRECTORY / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def room_load(rows, voltage):
    return [row for row in rows if row["family"] == "nominal"
            and int(row["input_V"]) == voltage and row["optical_specimen"] == "Fixed device, 25 C"]


def interpolate_frequency(target, left_value, right_value, left_hz, right_hz):
    fraction = (target - left_value) / (right_value - left_value)
    return math.exp(math.log(left_hz) + fraction * math.log(right_hz / left_hz))


def downward_crossings(frequency, values, target):
    return [interpolate_frequency(target, a, b, frequency[i], frequency[i+1])
            for i, (a, b) in enumerate(zip(values, values[1:])) if a >= target > b]


def log_interpolate(hz, frequency, values):
    return float(np.interp(math.log(hz), np.log(frequency), values))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("figure_5_11.pdf"))
    args = parser.parse_args()
    curves = read_csv("native_bode.csv")
    endpoints = read_csv("native_catalog_bounds.csv")
    print("Line   fast fc / PM     slow fc / PM     fitted fast PM bounds")
    plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":9.2, "pdf.fonttype":42,
                         "axes.labelsize":9.2, "axes.titlesize":10.2,
                         "xtick.labelsize":8.8, "ytick.labelsize":8.8,
                         "axes.spines.right":False, "axes.spines.top":False})
    fig, axes = plt.subplots(2, 2, sharex="col", figsize=(6.15, 4.12))
    fig.subplots_adjust(left=.126, right=.985, bottom=.112, top=.815, wspace=.26, hspace=.17)
    for (color, line, mark), voltage in zip(STYLE, VOLTAGES):
        rows = sorted(room_load(curves, voltage), key=lambda r:float(r['Hz']))
        frequency = np.array([float(r['Hz']) for r in rows])
        result = []
        for col, loop in enumerate(("fast", "slow")):
            magnitude = np.array([float(r[loop+"_dB"]) for r in rows])
            phase = np.rad2deg(np.unwrap(np.deg2rad([float(r[loop+"_deg"]) for r in rows])))
            crosses = downward_crossings(frequency, magnitude, 0)
            if len(crosses) != 1:
                raise ValueError(f"{voltage} V {loop} loop has {len(crosses)} sampled downward crossings")
            fc = crosses[0]
            phi = log_interpolate(fc,frequency,phase)
            result += [fc, phi+180]
            axes[0,col].semilogx(frequency, magnitude, color=color, linestyle=line,
                                linewidth=1.65, label=f"{voltage} V")
            axes[1,col].semilogx(frequency, phase, color=color,linestyle=line,linewidth=1.65)
            for row, y in enumerate((0,phi)):
                axes[row,col].scatter([fc], [y], s=21, marker=mark,
                                    edgecolors=color, facecolors="none", linewidths=.9, zorder=5)
            if loop == "fast":
                crossings = downward_crossings(frequency, phase, -180)
                if len(crossings) != 1:
                    raise ValueError(f"{voltage} V: inspect phase crossings individually")
                gain_margin = -log_interpolate(crossings[0], frequency, magnitude)
                print(f"{voltage} V nominal fast check: {log_interpolate(10,frequency,magnitude):.2f} dB at 10 Hz; "
                      f"gain margin {gain_margin:.2f} dB at {crossings[0]/1000:.3f} kHz.")
        limits = [float(r['native_PM_deg']) for r in endpoints if int(r['input_V']) == voltage]
        print(f"{voltage} V   {result[0]:.1f} Hz / {result[1]:.2f}°   "
              f"{result[2]:.2f} Hz / {result[3]:.2f}°    {min(limits):.2f}°–{max(limits):.2f}°")
    tones = read_csv("switched_response.csv")
    frequencies = np.array([float(r['f_Hz']) for r in tones])
    gain = np.array([float(r['loop_dB']) for r in tones])
    angle = np.array([float(r['phase_deg']) for r in tones])
    fc = downward_crossings(frequencies, gain, 0)[0]
    print(f"50 V signed switching test: {fc:.1f} Hz, {180+log_interpolate(fc,frequencies,angle):.2f}°")
    for ax, values in ((axes[0,0], gain),(axes[1,0], angle)):
        ax.plot(frequencies, values, linestyle="none", marker="o", markersize=3.0,
                markeredgecolor="#212732", markerfacecolor="white", markeredgewidth=.8,
                label="Switched, 50 V",zorder=8)
    for col, (title, limits, ticks, ticklabels) in enumerate((
        ("Fast voltage loop", (10, 1e5), (10,100,1000,10000,100000), ("10","100","1k","10k","100k")),
        ("Precision loop, fast loop closed", (.2,1000), (1,10,100,1000), ("1","10","100","1k")))):
        axes[0,col].set_title(title, fontsize=9.6, weight="bold", pad=6)
        axes[0,col].axhline(0,color=".35",linewidth=.75,linestyle=":")
        for row in (0,1):
            axes[row,col].set_xlim(limits); axes[row,col].grid(True,which="major",color="#d9dde1",linewidth=.65)
            axes[row,col].tick_params(axis="both",which="major",pad=2,length=3)
        axes[1,col].set_xlabel("Frequency (Hz)")
        axes[1,col].set_xticks(ticks, ticklabels)
    axes[0,0].set_ylim(-80,65)
    axes[0,1].set_ylim(-105,35)
    axes[1,0].set_ylim(-390,-30)
    axes[1,1].set_ylim(-290,-40)
    axes[1,0].axhline(-180,color=".35",linewidth=.75,linestyle=":")
    axes[0,0].set_ylabel("Return magnitude (dB)")
    axes[1,0].set_ylabel("Return phase (degrees)")
    handles, labels = axes[0,0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(.56,.997),
               ncol=4, frameon=False, handlelength=2, columnspacing=1.2, fontsize=9.2)
    fig.savefig(args.out)
    plt.close(fig)


if __name__=="__main__":
    main()
