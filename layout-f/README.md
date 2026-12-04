# Group 15 · Routed Layout F

Open [Group15_FullBridge.kicad_pro](KiCad/Group15_FullBridge.kicad_pro) in KiCad. This is the 40–60 V input, 12 V / 5 A converter with the 14:5:5 ETD34 transformer, 12 µH ETD29 choke, 150 µF C3 and four 560 µF output capacitors.

**40 V load-return addendum.** The original switched run ended at 11.39 ms. The subsequent [winding-equivalent replay](../load-return-40V/00_README.md) gives 12.85 ms to settle within 12 V +/-1%. The [independent PLECS model](../plecs/README.md) gives 13.23 ms. The release table below records the original run.

**Board SHA-256** `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab`

This revision is ready for the university report. One simulation result remains open: sustained 40 V nominal load-return settling within 12 V ±1%.

| Input at J1 | J2 mean at 5 A | J2 ripple p–p | Bridge bus | Nominal return to ±1% | Estimated efficiency including J7 |
|---|---:|---:|---:|---:|---:|
| 40 V | 12.0001 V | 1.15 mV | 39.913 V | Open | 86.25% |
| 50 V | 12.0001 V | 4.07 mV | 49.922 V | 6.92 ms | 85.32% |
| 60 V | 12.0001 V | 6.03 mV | 59.927 V | 5.23 ms | 84.88% |

[Schematic](Views/Schematic.pdf) · [Annotated layout](Views/Annotated_layout.pdf) · [Copper layers](Views/Copper_layers.pdf) · [Top assembly](Views/Assembly_top.png) · [Underside assembly](Views/Assembly_bottom.png) · [Purchasing BOM](CAD_verification/Procurement/Purchasing_BOM.csv) · [Diode mounting section](KiCad/assembly/Diode_heatsink_drawing.pdf)

[Layout E / first routed F / revised F / limit / remaining margin](results/comparison/Comparison.csv) · [Worked 200 kHz harmonic, damping and impedance](results/input_filter/Worked_harmonic_and_input_impedance.md) · [Reproduction command and prerequisites](REPRODUCTION.md)

The three 40 ms switched regulation runs include the converter power stage, the current-mode controller and both voltage-feedback loops. Separate device-level cases resolve gate-driver power and switching spikes. The cold-start study runs the complete startup envelope and replays its limiting intervals with switching and the protection latch active. Firmware on/off timing is checked against the precharge plant. The differential-mode fixtures give the secondary a numerical voltage reference. On the board, SGND and the primary returns are separate nets with an enforced 8 mm isolation rule. Each simulation identifies its board, device population and measurement interval.

Several long runs started during the CC14 change. Their warm circuits already used the fitted 1.50 µF. Those result folders retain the original measured deck and an independent comparison against the newly generated deck and its libraries. Startup and interlock evidence uses the revised capacitor and its extended tolerance corners.

## Input filter and timing

LCON1, the 250 V Würth 74436410150, sits on the underside. The ES3D catch diode sits on the front next to the choke lands. J1 stays at the board edge. The nearest film capacitor is 34.45 mm outside the HS2 airflow corridor. [Placement changes and clearances](CAD_verification/Physical_fit/Placement_decisions.md)

At 60 V and 5 A the terminated differential-mode LISN port fell from 90.00 dBµV on E to 33.54 dBµV at 200 kHz. The smallest modeled 150 kHz–30 MHz clearance was 4.17 dB at 1.836 MHz and 60 V. At 40.00 V and 5 A the guarded pulse reserve was 15.48 ns at 204 kHz and a 200 ns gap. E gave 20.58 ns, the first routed F gave 15.46 ns, and the pre-routing prediction was 14.46 ns. At 2.5 A through the input path the revised reserve was 13.13 ns.

For the report's differential-mode conducted-noise objective, the filter is worth fitting. It removes 56.46 dB at the 60 V fundamental and clears the modeled worst harmonic. The 185.5 × 124.5 mm board has 31.1% more area than E, and the revised input path uses 5.10 ns of E's low-line reserve. Keeping the original E loss budget and substituting the changed hardware gives +0.19, +0.20 and +0.20 W at 40, 50 and 60 V. The revised whole-board estimates differ from published E by -0.40, -0.34 and -0.33 W at equal 60 W output. They also reflect updated switching-loss estimates, J7 allocation and stored-energy accounting.

At 60 V / 5 A the two added magnetic branches, their copper and the three film branches account for 22.8 mW of modeled loss, including 0.3 µW in the three 15 mΩ damping resistors. The isolated bypass driver uses 0.385 W from J7, compared with 0.182 W allocated to the relay LED on E. [Component losses](results/power/component_losses.csv)

The 100 µs line ramps excited the filter. The bridge bus reached 66.93 V on the rising step and 33.16 V on return, with the first two cycle-averaged extrema indicating 5.35 and 5.46 kHz respectively. The 100 V bus capacitors retain 33.07 V of rating margin. J2 ranged from 11.838 to 12.024 V and recovered within 1% in 0.171 ms after the down-ramp. [Line-step waveforms](results/line/line_disturbance.png)

## Startup, regulation and protection

The WIMA 1.50 µF CC14 uses the same lands as the earlier 2.2 µF part. The earlier soft start exceeded the 885 mV early-trip threshold at 60 V. The revised tests exercise 1.20–1.80 µF at CC14 and 12 µF and 33 µF effective capacitance at the secondary reference. The smallest simulated interval between BUS_READY and a normal first PWM command was 95.73 ms. The two distinct historical inrush cases are identified in the [choke replay results](results/plug/historical_pulse_widths.csv). The 60 V operating grid reached 8.295 A at J1 and 100.74 V across the 250 V choke on different corners.

RF1 stays at 38 kΩ. RP1 was selected once at 50 V / 5 A and frozen at 37,999.50 Ω. The largest load-removal rise was 248.70 mV at 50 V. The largest absolute peak was 12.2681 V at 60 V. Their limits are 360 mV and 12.360 V. At the weak-optocoupler corner, the 40 V and 50 V cases opened the load after 2 ms and the 60 V case after 20 ms. The two shorter warmups showed 2.8 and 2.7 mV pre-release drift. All six cases disconnected 5 A for 4 ms. The three weak-optocoupler cases and the 50 V and 60 V nominal cases each observed 20 ms after restoration. At 40 V the original nominal run measured a 11.3625 V minimum. A second switched run reconstructed the state at 49.000 ms. The RMS difference in cycle-averaged J2 over the scored overlap was 0.411 mV. The combined record extends 11.392 ms beyond load restoration. The overvoltage assist operated seven times near 12.165 V. J2 ended at 12.0778 V and rising, with the overload latch clear. The sustained settling time remains open. [40 V return evidence](results/regulation/40/return_replay_receipt.json) The highest choke current before the overload latch operated was 8.2599 A at 60 V against 8.50 A. [Load and recovery waveforms](results/transients/load_events.csv) · [Overload chronology](results/transients/overload.csv)

At 50 V and 5 A the signed switched test gave 70.80° phase margin at 938 Hz. Exact checks at the six catalogue sweep extrema gave 46.97–74.61°. The project originally targeted 6 kHz feedback crossover. The final report records 1.717 kHz at 50 V on E. On this revision the nominal small-signal crossover is 0.955 kHz, with the oscillator at 200 kHz. The 28.7 kΩ / 11 nF network meets the requested 45–75° phase band. In the matched averaged comparison at 50 V, recovery to ±1% after restoring 5 A took 7.08 ms with this network and 1.54 ms with the earlier 82 kΩ network. [Compensation comparison](results/matched-recovery/matched_recovery.csv) · [Control assumptions and report references](results/control/warm_equivalence/Report_feedback_note.md)

## Loss, cooling and fault conditions

Including J1 and J7, estimated full-load efficiencies at 40, 50 and 60 V are 86.25%, 85.32% and 84.88%. The estimates combine measured simulation port power with the group's support-rail and loss budget and a correction for energy stored during the device-level measurement. The hottest calculated semiconductor junction is D1 at 103.4 °C, 40 V input. The models assume 50 °C local air and 1 m/s ducted inlet flow through HS2. [Two-supply calculation](results/power/two_supply_efficiency.csv) · [Thermal estimates](results/power/thermal_estimates.csv)

The 199.5 mA normal J7 maximum assumes the specified current-limited source and its connection sequence. A charged reservoir downstream of that limiter can deliver substantially more current. A welded bypass can draw 239.5 A at J1 even while firmware inhibits PWM. The fault-current and logic results are listed separately in the comparison.

KiCad reported zero configured ERC and DRC violations, zero unrouted items and zero schematic–PCB parity errors. All 726 numbered lands matched their nets. The [additional rule review](CAD_verification/Additional_rule_review) records optional footprint-filter naming hints, labelled nets and the intentional BPVM junction. The [CAD and mechanical checks](CAD_verification/Design_scope.md) include isolation, mounting clearances and CAM. Two gate-driver bodies use maximum-package envelopes for the mechanical check. The [purchasing evidence](CAD_verification/Procurement) covers capacitor effective values and lot conditions. The 4N35 transfer at the modeled LED currents, installed heatsink interface, assembled switching spikes and conducted emissions remain physical correlations for a future build.
