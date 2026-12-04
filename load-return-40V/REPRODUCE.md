# Reproducing the 40 V load return

This addendum accompanies `Group15_Layout_F_Final_Routed_Verification.zip`. The board identity, fitted values and hashes of the original evidence are in `audit/sealed_source_provenance.json`.

## Native case

The switched bridge runs at 40.00 V with a restored 5 A load and a 27 °C model temperature. RF7 is 28.7 kΩ, CF1 is 11 nF, RF1 is 38 kΩ, and RP1 is frozen at 37,999.50 Ω from the 50 V, 5 A room-temperature selection.

The earlier run restores the load at 44.00125 ms on the original clock. Both 49 ms cases start at 49.00000 ms on that clock, or 4.99875 ms after load return. The reference case preserves the original 13.00000 ms post-return stop setting. The separate winding-equivalent replicate requests 20.00000 ms after return. Each results table gives the actual observation endpoint.

The deck uses the archived 49 ms initial conditions for the controller and energy-storage elements. These states were reconstructed from retained evidence. The original integrator history was unavailable. `native/conditions.json` identifies the archived sources, and the overlap with the earlier switched record tests the restart before any new interval is used.

## Rerun

Extract the ZIP. With Python 3.11 or later, verify all included files from its top-level directory.

```text
python check_addendum.py
```

Run the deck with ngspice 47 in a fresh output directory. The path passed to `--out` must be new. For example, on Windows with ngspice on the command search path, run

```text
python check_addendum.py --ngspice ngspice_con.exe --out rerun_40V
```

The command copies the exact deck, its model library and ngspice settings into the output directory and writes `native.raw` and `case.log`. Allow several GB of temporary space for the raw adaptive output. The same invocation accepts the full path to the ngspice executable.

For the independently initialized winding-equivalent replicate, add `--case replicate` and choose another new output directory. Both cases use the saved 49 ms initial conditions. To extract the adaptive endpoint, J2, clamp gate and latch from a new ASCII raw capture, run `python tools/extract_native.py --case rerun_40V`.

## Recreate the figure and measurements

With Python, NumPy and Matplotlib installed, run the following command from the extracted directory.

```text
python scoring/score_return.py --data scoring --out rerun-plots
```

The compact waveform retains both samples bracketing each threshold crossing and local extrema for plotting. The analysis uses the retained data to recreate the PNG, vector PDF, band-occupancy intervals, clamp pulses and summary metrics.

Set `--data replicate/scoring` to recreate the independent replicate's figure and results.

Run `python plot_comparison.py . --out rerun-plots` to redraw the three signals overlaid on a common time axis. Each `results/waveform_for_plot.csv` also gives J2, clamp gate and latch on one clock for spreadsheet plotting. The source label identifies the gate measurement in each row. Signal values in this convenience CSV are interpolated between retained plotting samples. The metrics use the source arrays.

## Reading the signals

J2 is `v(out)`. The overvoltage clamp trace is `v(fwovgate)-v(s0)`, the MOSFET gate-to-source voltage. The overload latch is `v(mem)`. All three share the same native time coordinate. The waveform before the direct gate capture uses the detector replay driven by the previously recorded J2 waveform. The figure identifies the two sources.

Use the last complete adaptive sample in the raw capture as the observation endpoint. In the 49 ms continuation, the absolute time in seconds is `0.049 + time`. The time in milliseconds after restoration is `4.99875 + 1000*time`. Band crossings use the 11.88 V and 12.12 V limits with linear interpolation between their bracketing samples. The reported duration is continuous time inside the band.
