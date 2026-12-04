"""Reproduce the Section 5.6 response with PLECS exports and the released 50 V ngspice deck."""

import argparse
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def plecs_curves(package):
    def read_inputs(read):
        def response(name):
            columns = np.genfromtxt(io.BytesIO(read("results/" + name + ".csv")),
                                    delimiter=",", names=True)
            return columns["frequency_Hz"], columns["real_V_per_V"] + 1j * columns["imag_V_per_V"]
        frequency, plant = response("plant")
        fitted_frequency, fitted = response("fitted")
        measure = json.loads(read("results/measurements.json"))
        np.testing.assert_allclose(frequency, fitted_frequency, rtol=1e-10)
        return frequency, fitted / plant, measure["fitted"]["frequency_Hz"]

    if package.is_dir():
        return read_inputs(lambda name: (package / name).read_bytes())
    with zipfile.ZipFile(package) as archive:
        return read_inputs(archive.read)

def direct_ac(fixture):
    source = (fixture / "case.cir").read_text()
    start = source.index("Vdcj2 out actest 12")
    end = source.index(".options reltol=", start)
    # Replace the plant and command perturbation with a J2 voltage source. Keep
    # every feedback component, its loading, and the 2.627 V precision-trim bias.
    direct = source[:start] + "Vtest out 0 DC 12 AC 1\n" + source[end:]
    original = "wrdata response.dat -v(vcommand)/v(drive)"
    assert direct.count(original) == 1
    direct = direct.replace(original, "wrdata response.dat -v(vcommand)/v(out)")
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        for companion in [".spiceinit", "spice.rc", "TL431_vendor.lib"]:
            shutil.copyfile(fixture / companion, work / companion)
        (work / "feedback.cir").write_text(direct)
        subprocess.run(["ngspice", "-b", "-o", "feedback.log", "feedback.cir"],
                       check=True, cwd=work, stdout=subprocess.DEVNULL)
        frequency, real, imag = np.loadtxt(work / "response.dat", unpack=True)
        op = np.loadtxt(work / "op.dat")
    assert abs(op[-2] - 12) < 1e-5 and abs(op[-1] - 2.627016528795) < 1e-6
    return frequency, real + 1j * imag, op


def gain_phase(z):
    return 20 * np.log10(abs(z)), np.rad2deg(np.unwrap(np.angle(z)))


def crossover_reading(frequency, response, crossover):
    return [float(np.interp(np.log(crossover), np.log(frequency), values))
            for values in gain_phase(response)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plecs_package", type=Path, help="PLECS ZIP or its extracted directory")
    parser.add_argument("ngspice_50v_folder", type=Path)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    p_freq, p_feedback, fc = plecs_curves(args.plecs_package)
    n_freq, n_feedback, op = direct_ac(args.ngspice_50v_folder)
    for name, f, z in [("plecs", p_freq, p_feedback), ("ngspice", n_freq, n_feedback)]:
        cols = np.column_stack((f, z.real, z.imag, *gain_phase(z)))
        np.savetxt(args.out / (name + "_feedback.csv"), cols, fmt="%.12g",
                   delimiter=",", header="frequency_Hz,F_real,F_imag,gain_dB,phase_deg",
                   comments="")
        print(f"{name} at {fc:.5f} Hz: {crossover_reading(f, z, fc)}")
    print("DC I_LED [A], V_command [V], J2 [V], trim [V]:", op[[1,2,-2,-1]])
    plt.rcParams.update({"font.size":10.2, "font.family":"DejaVu Sans", "axes.linewidth":.7,
                         "axes.spines.top":False, "axes.spines.right":False,
                         "pdf.fonttype":42, "axes.labelcolor":"#202833",
                         "axes.edgecolor":"#65717b"})
    fig, axes = plt.subplots(2,1,sharex=True,figsize=(6.15,3.98))
    fig.subplots_adjust(left=.14,bottom=.15,right=.975,top=.88,hspace=.22)
    plecs_color = "#9c390d"
    curve_color = "#244b68"
    point_readings = crossover_reading(p_freq, p_feedback, fc)
    for ax, native, fitted, value, note, location in zip(
            axes, gain_phase(n_feedback), gain_phase(p_feedback), point_readings,
            [f"{point_readings[0]:+.2f} dB at {fc:.0f} Hz", f"−{abs(point_readings[1]):.2f}° at {fc:.0f} Hz"], [(1800,6.4),(1750,-12.7)]):
        ax.semilogx(n_freq, native, color=curve_color, lw=1.6, label="ngspice, direct feedback injection")
        ax.plot(p_freq, fitted, ls="none", marker="o", ms=3.9, mew=1, mec=plecs_color,
                mfc="white", label="PLECS, loop gain ÷ plant gain")
        ax.axvline(fc, lw=.9, ls=":", color="#6e7579", zorder=0)
        ax.plot(fc, value, marker="D", color=plecs_color, ms=4.8, zorder=4)
        ax.annotate(note, xy=(fc, value), xytext=location, fontsize=9.6, color=plecs_color,
                    arrowprops=dict(arrowstyle="-",lw=.8,color=plecs_color,shrinkB=4),
                    ha="left", va="center", bbox=dict(facecolor="white",alpha=.85,edgecolor="none",pad=1.5))
        ax.set_xlim(95,10500)
        ax.grid(axis="both", which="major", linewidth=.5, color="#d3d9db")
        ax.tick_params(axis="both", which="major", length=3)
    axes[0].set_ylabel("Gain (dB)")
    axes[0].set_ylim(-4,12)
    axes[0].set_yticks([-4,0,4,8,12])
    axes[1].set_ylabel("Phase (degrees)")
    axes[1].set_ylim(-75,-7)
    axes[1].set_yticks([-70,-50,-30,-10])
    axes[1].set_xlabel("Frequency (Hz)")
    axes[1].set_xticks([100,300,1000,3000,10000],["100","300","1k","3k","10k"])
    axes[0].legend(loc="lower center",bbox_to_anchor=(.5,1.04),ncol=2,frameon=False,
                   fontsize=9.3,handlelength=1.9,columnspacing=1.7)
    for suffix in ["pdf","png"]:
        fig.savefig(args.out/("fitted_compensator."+suffix),dpi=220)
    plt.close(fig)


if __name__ == "__main__":
    main()
