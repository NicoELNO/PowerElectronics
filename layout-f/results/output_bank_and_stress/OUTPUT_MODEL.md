# Routed FW8 output bank and device voltages

Native board SHA-256 `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab`. This revision uses CC14 = 1.50 µF. The VOUT/SGND five-port network was re-extracted from the native FW8 file.

All derived cases start with the calibrated 800 µs detailed power deck at each input. The final-board SHA and each source deck's SHA must agree with the corresponding KiCad board and conditions record. Each measurement uses the interval from 700 µs to 800 µs at 5 A. The 40 ms closed-loop regulation run is a separate test.

## Output capacitor bank

Five independent ports run from L1 pad 2 over VOUT to C3/C7/C8/C9/C10 pad 1 and return from each capacitor's pad 2 over SGND to T1 centre tap pad 4. The four-layer extraction uses the final filled copper, pads and barrels, a 0.50 mm grid, a 0.65 contact fraction and 13 current-redistribution iterations. The native-port matrices include resistance and mutual inductance between the branches. Each transient uses the copper resistance at 100 °C (0.393%/°C) and the original 150 µF/13 mΩ C3 and four 560 µF/12 mΩ capacitors. The next step uses the time-domain waveform of the summed bank current and distributes its harmonics through this coupled network.

Each mixed-capacitor corner gives one selected branch +20% C and one quarter of its published maximum ESR; the other four take −20% C and the listed maximum ESR. This is a declared 4:1 ESR spread. The vendor gives a maximum ESR and a ripple-current rating at 100 kHz/105 °C. The table retains AC-only RMS, nominal native time-domain RMS, band contributions and margin to the catalogue rating. Package internal ESL tolerance and an absolute minimum ESR are outside this model.

## Rectifier and MOSFET stress

Five high-line runs fit the STPS10M120SF diode card across each physical secondary rectifier in the existing detailed power stage. The original separate 350 pF capacitors are removed so the ST junction capacitance is counted once. Cases cover 27/100 °C, 5/10 nH per half-secondary and 3.0/1.5 ns maximum timestep. The guarded run adds 0.5 µH primary leakage and increases primary capacitance from 100 to 300 pF. An ideal 5 A source loads J2. The historical CSV field Iout_mean_A is the measured mean output-choke current in this short window; the capacitors can supply the difference during settling. J2, average choke current, D1/D2 reverse stress and loss, Q1–Q4 die and terminal voltage, and choke winding RMS voltage are recorded. Each D1/D2 margin is referred to its individual 120 V rating; each MOSFET to 200 V. These voltage measurements use the electrical device equations and modelled parasitics. The separate thermal calculations use losses and the assumed installed HS1/HS2 boundary conditions.

The warmed converter gives 73.9204 V across D1 and 73.9258 V across D2 at 60 V input and 5 A load, leaving 46.0796 and 46.0742 V to their ratings. That 39.9–40.0 ms measurement uses a smooth 0.66 V / 14 mΩ rectifier and a 55 ns maximum step. The ST diode model at 100 °C with 5 nH per half-secondary and a 1.5 ns maximum step gives 73.8209 and 73.8236 V. The [six-device envelope](high_line_device_envelope.csv) keeps both measurements and identifies the larger observation for each part. The [operating-point records](regulated_device_observations.csv) retain the source deck, board and result fingerprints.

The forced-commutation postprocessor reads the 17 actual 60 V bridge-case waveforms. The route's V1 bus port identifies the Q1/Q2 half bridge and the V3 port identifies Q3/Q4. High and low devices are scored separately at both silicon and terminal nodes. It only accepts converged cases bound to the selected KiCad SHA.

## Body-diode recovery and package voltage slope

The 21 two-pulse runs contain 126 complete voltage transitions when the die and package are counted separately. The table gives the steepest result at each input. A complete transition runs from 10% to 90% of J1. The raw slope uses successive unfiltered ngspice samples.

| J1 (V) | Package 10–90% mean (V/ns) | Package maximum within 10–90% (V/ns) | Die 10–90% mean (V/ns) | Die maximum within 10–90% (V/ns) | Package peak on entire waveform (V/ns) | Solver interval at that peak (ps) |
|---:|---:|---:|---:|---:|---:|---:|
| 40 | 1.525 | 2.753 | 2.041 | 2.854 | 20.45 | 8.46 |
| 50 | 1.651 | 3.100 | 2.169 | 3.072 | 20.97 | 9.30 |
| 60 | 1.852 | 3.513 | 2.267 | 3.394 | 19.23 | 11.58 |

The whole-waveform package peaks occurred after Q1 had reached 37.37, 46.86 or 59.20 V at its die. The terminal voltage changed by 0.173, 0.195 and 0.223 V during the respective solver steps. The simultaneous die slopes were −0.0012, +0.128 and −0.929 V/ns. Raw values and diode current and charge appear in `forced_slew/body_diode_slew.csv` and the per-line witness waveforms. The 1 ns moving-window package peak was at most 3.476 V/ns.

ST specifies 12 V/ns for peak **diode-recovery** voltage slope with source-drain current ≤40 A, di/dt ≤200 A/µs, drain supply inside the breakdown rating and junction temperature inside rating. Its datasheet gives the switching test circuit but does not specify a sampling aperture for the slope. The complete transition uses the 10–90% convention illustrated in onsemi AN-9010. [ST STF40NF20, Table 1](https://www.st.com/resource/en/datasheet/stf40nf20.pdf) · [onsemi AN-9010, Figure 24](https://www.onsemi.com/pub/Collateral/AN-9010.pdf)

A separate DC simulation verified the sign of the intrinsic diode-current observable on the same VDMOS model. With the gate held at the source, it gives +32.54 A at −1 V drain-source and −0.81 µA at +1 V. The dynamic observable also includes displacement current. The greatest positive value from 100 ns before each modeled 10% crossing through its 90% crossing was 70.1 mA. The largest instantaneous absolute di/dt in those windows was 670 A/µs. The intrinsic and complete-transition voltages support a modeled stress assessment. A quantitative claim under the manufacturer's particular recovery test requires matching its commutation conditions and measurement bandwidth. Each crossing and the corresponding current are in `forced_slew/all_recovery_edges.csv`.

## Repeatability

All 21 forced-switching replays reached 5.65 µs and the three limiting cases were repeated independently at the native sample rate. The three original full-stage source decks, three routed capacitor-bank cases, five rectifier cases, 21 forced commutations and three slope witnesses matched the preceding revision in all executable circuit statements and referenced device models. The 166 comparable current, voltage, slope and extracted copper observations agree to the retained precision. This comparison covers warm operation. The separate startup runs use CC14 at its revised 1.50 µF nominal value and the documented tolerance corners. See `correlation/correlation.json` and `canonical_power_seeds.csv`.
