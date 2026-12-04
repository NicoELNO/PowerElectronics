Figure 5.11 — Group 15, Layout F, room-temperature 4N35, rated load (5 A)

Extract the complete ZIP first and run the commands below from the folder containing this file. `ngspice` must be on PATH. The AC replay uses Python 3 and ngspice 47. The signed switching check also needs NumPy. Drawing the figure needs NumPy and Matplotlib.

1. Regenerate the six nominal AC curves

    python3 replay.py

The script runs the fast and combined fixtures in temporary folders at 40, 50 and 60 V. Each frequency sweep contains 1995 samples from 0.2 Hz to 99.999 kHz. The results are written to replay_curves.csv. The script compares the calculated gain and phase with every plotted frequency in native_bode.csv. All three original fast-injection circuits, local model libraries and ngspice startup files are preserved. For a manual fast check at 50 V, open 50V/ and run `ngspice -b -o run.log case.cir`. response.dat lists frequency, real return ratio and imaginary return ratio. op.dat contains the LED, command and output DC operating points.

The fast return is −V(vcommand)/V(drive) with the precision correction held at its DC value. In combined.cir the precision correction also responds to an AC perturbation. Writing T_b for the combined return and T_f for the fast one, the slow return with the fast loop closed is (T_b − T_f)/(1 + T_f). Form this ratio using complex numbers before taking gain and phase. The fitted compensation is 28.7 kΩ / 11 nF, the optical pole is 16 kHz and the precision-loop capacitor CP2 is 100 nF. The primary command model samples every 5 µs and includes a 400 ns transport delay. The nine states retain four converter states and add the filter-choke and cable/source currents, the input bulk and local ceramic capacitor voltages and the film-bank voltage.

The three `case.cir` files come unchanged from results/control/matched_compensation/nominal_{40,50,60}V/routed/ in Group15_Layout_F_Final_Routed_Verification.zip. Each `combined.cir` uses that line's original sampled plant and trim. The common precision injection wiring is from results/control/precision_native/nominal/101.3nF/case.cir with CP2 set to its nominal 100 nF. At 50 V changing CP2 alone recovers the combined fixture from that witness. The release's operating_response.py defines the same complex return-ratio calculation. The .lib is the group's release-specific TL431 model with adapted cathode compliance and DC bias. Its source comments identify the underlying TI model.

2. Redraw Figure 5.11 from the archived sweeps and 50 V switched points

    python3 replot_control.py --out figure_5_11.pdf

This command uses native_bode.csv, native_catalog_bounds.csv and switched_response.csv in the same folder. It prints the margins and reproduces the figure from recorded data. The scan selects `nominal` and `Fixed device, 25 C`; RP1 has the same 37,999.50 Ω setting at all three lines. The three fast crossovers are approximately 931.8, 955.1 and 974.3 Hz. The three precision returns cross at about 3.80 Hz. Interpolation on the plotted grid of 333 points per line can differ slightly from interpolation on the full AC sweep. The catalog minima and maxima printed by the plotting command come from separate tolerance cases.

3. Regenerate the open-circle switched comparison at 50 V (optional, slower)

    python3 replay_switched.py

This runs the two original plus/minus transient decks and writes replay_switched.csv. The script subtracts the paired waveforms, projects them onto the 13 injected frequencies and takes the complex command-to-drive return ratio from 7.5 to 12.5 ms. The DC trim is held; both decks use the settled converter at 50 V and 5 A. The archived result is 937.57 Hz and 70.80°. The model, simulation settings and 3 mV per tone are in the decks. If the two original runs have already produced plus/uniform.dat and minus/uniform.dat, use `python3 replay_switched.py --from-runs path/to/run/folder` to score them again.

The board SHA-256 is ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab. sources.csv records release paths and SHA-256 hashes for the unchanged inputs. In the archived waveforms the source-board hash differs from the assessed-board hash because the group transferred settled results after establishing warm-model equivalence. The release records this in results/control/warm_equivalence/ and results/injection/Rescore.md. Its changed soft-start capacitors have the same settled voltage, above the command voltage in these tests.

40 V, 1.5 A switched cross-check

The limiting fitted-component corner has a separate signed switching replay. See 40V-1p5A-switched/README.md for the two decks, the stored gain and phase measurements and the replay command.
