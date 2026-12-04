# Final controller data — Chapter 5

The fast measurement uses the primary command-to-J2 plant and the isolated feedback return path. The precision measurement opens the slow path while the fast path remains closed. For the nominal curves select 5 A and the fixed room-temperature 4N35 specimen at each input. In the exported frequency array this is the pair of keys `family=nominal`, `optical_specimen=Fixed device, 25 C`. The chosen room DC CTR anchor is 0.9 and the modelled optical pole is 16 kHz.

From the extracted plot-data package, run:

    python3 -m pip install numpy matplotlib
    python3 ch5/replot_control.py --out figure_5_11.pdf

The output plots the two nominal return ratios at 40, 50 and 60 V and overlays the independent 50 V signed switched measurement on the fast response. The script prints crossovers, phase margins, and the directly checked fitted-component extrema behind Table 5.8. It linearly interpolates gain in dB and unwrapped phase against log frequency. Gain margin is the negative loop magnitude in dB at a negative-real-axis crossing. The three reported nominal curves each have one such crossing within the sampled 0.2 Hz–98.69 kHz band. The switched injection covers 0.4–4.6 kHz.

Original files from Group15_Layout_F_Final_Routed_Verification.zip are listed below. CSV files are unchanged.

- native_bode.csv and native_loops_and_bias.csv — results/control/nominal/. The first supplies the plotted arrays. The second includes DC operating points and crossover results for all optocoupler cases.
- native_catalog_bounds.csv — results/control/catalog_full/. Group by input voltage and take the minimum and maximum of native_PM_deg for the component and optical bounds in Table 5.8.
- switched_response.csv — results/injection/. Native signed perturbation measurements at 50 V and 5 A. The paired-deck checksums are from results/control/warm_equivalence/native_switched_decks.csv.
- compensation_comparison.csv — results/control/matched_compensation/. The older and fitted networks on the same extracted plant with the same optical sample.
- compensation_and_recovery.csv — results/control/warm_equivalence/. The corresponding averaged load-return trade-off in Section 5.6.2.
- vendor_timing.csv — results/timing/. The final 40 V guarded and direct timing budgets. In the release, simulator/simulation_FW/summarize.py uses 0.03411556264 Ω for the reference diagonal at 100 °C; extraction/routed.json gives the resistance correction of −0.00253607326 Ω and the program applies zero additional inductance debit in this case.

The current-loop, PLECS course examples and earlier-board technical comparisons are indexed separately in Appendix E. The file names and SHA-256 columns in these exports identify the actual release and the numerically equivalent warmed feedback models.
