"""Reproduce Fig. 3.12 from the supplied Layout F regulation and overload results."""
import argparse
import csv
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

HERE = Path(__file__).resolve().parent
LIMIT_A = 8.50
LATCH_THRESHOLD_V = 2.5
INK, BLUE, RUST, GREY, GRID = "#17232c", "#165677", "#a04b26", "#53606b", "#dce1e4"


def read_numeric_csv(name):
    with (HERE / name).open(newline="", encoding="utf-8-sig") as file:
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(file)]


def plot(output):
    rated = read_numeric_csv("choke_current_limits.csv")
    samples = read_numeric_csv("overload_60V_native_window.csv")
    latch_s = next(s["time_s"] for s in samples if s["latch_V"] > LATCH_THRESHOLD_V)
    trace = [((s["time_s"] - latch_s) * 1e6, s["choke_A"]) for s in samples]
    c = Canvas(str(output), pagesize=(492, 193), invariant=1)
    c.setTitle("Output choke current at rated load and during overload")

    def label(x, y, string, size=9.6, align="left", color=INK):
        c.setFillColor(HexColor(color))
        c.setFont("Helvetica", size)
        draw = {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[align]
        draw(x, y, str(string))

    def stroke(color, width, dash=()):
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(width)
        c.setDash(list(dash))

    def line(x1, y1, x2, y2, color, width=1.0, dash=()):
        stroke(color, width, dash)
        c.line(x1, y1, x2, y2)

    def marker(x, y, radius=2.6):
        c.setFillColor(HexColor(INK))
        c.circle(x, y, radius, stroke=0, fill=1)

    def y(current):
        return 37 + (current - 3.5) * 105 / (9.1 - 3.5)

    def x_time(t_us):
        return 264 + (t_us + 3.3) * 218 / 5.4

    for left, right in [(26, 217), (264, 482)]:
        for tick in range(4, 10):
            line(left, y(tick), right, y(tick), GRID, 0.45)
            label(left - 4, y(tick) - 3, tick, 9.5, "right", GREY)
        line(left, 37, left, y(9.1), GREY, 0.7)
        line(left, 37, right, 37, GREY, 0.7)
        line(left, y(LIMIT_A), right, y(LIMIT_A), RUST, 0.9, (3, 2))

    for x, row in zip((60, 120, 180), rated):
        lo, hi = y(row["rated_min_A"]), y(row["rated_max_A"])
        line(x, lo, x, hi, BLUE, 2.1)
        line(x-4, lo, x+4, lo, BLUE, 1.3)
        line(x-4, hi, x+4, hi, BLUE, 1.3)
        marker(x, y(row["overload_peak_A"]))
        label(x, 23, int(row["line_V"]), 9.6, "center")

    line(x_time(0), 37, x_time(0), y(9.1), GREY, 0.75, (2, 2))
    stroke(BLUE, 1.45)
    path = c.beginPath()
    path.moveTo(x_time(trace[0][0]), y(trace[0][1]))
    for t_us, amps in trace[1:]:
        path.lineTo(x_time(t_us), y(amps))
    c.drawPath(path)
    peak_t, peak_a = max(trace, key=lambda point: point[1])
    marker(x_time(peak_t), y(peak_a), 2.3)
    label(x_time(peak_t) + 6, y(LIMIT_A) + 3, f"{peak_a:.3f} A")
    label(x_time(0) + 3, y(4) - 2, "Latch", color=GREY)
    for tick in range(-3, 3):
        label(x_time(tick), 23, tick, 9.6, "center")

    label(26, 179, "(a) Rated load and overload", 12)
    label(264, 179, "(b) Overload at 60 V input", 12)
    line(26, 165, 37, 165, BLUE, 1.8)
    label(41, 162, "5 A min–max")
    marker(116, 165, 2.5)
    label(122, 162, "Overload peak")
    line(264, 165, 279, 165, RUST, 1.0, (3, 2))
    label(283, 162, "8.50 A hot-inductance check")
    label(26, 148, "Choke current (A)", color=GREY)
    label(264, 148, "Choke current (A)", color=GREY)
    label(122, 6, "Input voltage (V)", 10.1, "center")
    label(373, 6, "Time from latch assertion (µs)", 10.1, "center")
    c.showPage()
    c.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("fw8_audit_choke_peaks.pdf"))
    plot(parser.parse_args().output)
