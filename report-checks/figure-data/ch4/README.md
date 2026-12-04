# Chapter 4 measurements

The final KiCad board used by the source archive has SHA-256
ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab.

## Initial-charge pulse width

Run `python3 etsi_pulse.py` from this folder to redraw the figure from
`pulse_widths.csv` and `etsi_figure4.csv`. Python needs NumPy and Matplotlib.
To repeat all six transient simulations with ngspice 47 and the included cold-plug circuit, run

    python3 etsi_pulse.py --simulate --output cold_plug

The script takes the released 60 V high-current cold-plug netlist
`results/plug/witness/60V_J1_peak_A/case.cir`. It changes only applied voltage
and measurement/acquisition commands. It retains the original topology, initial
conditions and component values. The maximum transient step is increased from
0.12 ns to 0.2 µs to cover the full 12 ms initial charge. ngspice still uses
adaptive shorter steps at the 10 ns input edge. The 60 V peak from this
extended replay was 8.2962 A, compared with the original high-resolution
8.2951 A; use the latter for the connector peak. The chart uses the initial
charging pulse up to 12 ms, before the bypass is enabled. It does not evaluate
the later bypass closure or label the 40/50/60 V project sweep as an ETSI test.

Current-level crossing times are linearly interpolated in the raw ngspice output
`charge.dat`. At each level the first-to-last crossing time span encloses
intermediate ringing. Levels still exceeded at the end of the record are
excluded. The transformed traces for 40.5, 48 and 57 V and the published limit
share a reference of 1.25 A (60 W / 48 V, ideal input-current reference). This
is a stricter modelling choice than assigning supply losses to the 48 V input
current. It is not a manufacturer's declared full-load current or an EN
61000-4-29 generator test. ETSI defines no limit below 0.1 ms. The plot displays
0.025–10 ms and current ratios greater than or equal to 0.1.

The guide points are from the plotted vector curve in Figure 4, p. 19 of ETSI
EN 300 132-2 V2.8.1 (2024-10). To audit the digitisation, install PyMuPDF and run

    python3 digitise_etsi.py en_30013202v020801p.pdf etsi_figure4.csv

Standard: https://www.etsi.org/deliver/etsi_en/300100_300199/30013202/02.08.01_60/en_30013202v020801p.pdf

## Input capacitor current and bridge diode loss

    python3 replay_input_parts.py /path/to/Group15_Layout_F_Final_Routed_Verification.zip --out stages

The script extracts the 40, 50 and 60 V released cases from
`results/native_cases/power`, adds voltage/current observations, leaves the
circuit and operating point intact and averages from 700 µs to 800 µs. The
load at J2 is the case's independent 5 A source. The CSV gives C1, C5 and C6
total RMS branch currents, signed terminal loss and reverse-voltage maximum
for DBLK1–4 and DFW1–4. The four series-blocker losses sum to 0.9871, 0.7873
and 0.6518 W; they are already inside the port power, not an item to add.
Net freewheel-device power in the rated-load windows changes sign at the
sub-milliwatt level; the magnitudes do not establish an independent thermal
model. Forced reverse-voltage peaks use completed cases in the release's
`results/forced_edges/bridge_forced_results.csv`, columns
`block_reverse_V` and `freewheel_reverse_V`. The worst values are 12.1766
and 69.9977 V. Separate forced-edge and overload cases cannot be assigned the
full-load average dissipation.

## Differential-mode input filter

Run `python3 filter_verification_plot.py --out fw8_filter_checks.pdf` to recreate
all three panels from the filter_receiver.csv, filter_damping.csv and
filter_impedance.csv data here. Add `--release /path/to/Group15_Layout_F_Final_Routed_Verification.zip`
to re-extract these files. The sources are the limiting 60 V LISN receiver case,
the 60 V source-to-bus gains and the limiting fixed-duty 40 V impedance case.
Horizontal axes are in MHz for the receiver and kHz in the two lower panels.

The input-capacitor and diode-loss replay needs the original three power-stage decks, including the TI TL431-based reference and UCC27211 models, Thomatronik SS2H10 and STMicroelectronics rectifier models. Readers with a copy of the report attachment can extract `ch4/input_cases.zip` from `fw8_plot_data.zip` and give that ZIP to `replay_input_parts.py`. The deposited CSV contains the results of all three runs.
