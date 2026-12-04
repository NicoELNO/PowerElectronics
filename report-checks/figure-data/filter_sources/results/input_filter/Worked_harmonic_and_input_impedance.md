# Input-filter verification · Layout F

Board `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab` · 60 V receiver capture 2026-12-04 UTC · Würth 74436410150 inlet choke. All voltages below are simulated.

## From bridge current to one LISN port

At 60 V and 5 A, the sum of the two high-side branch currents has a weighted mean of 1.09160 A in the final 200 µs. The differential model has a 100 µH feed choke, 50 nF coupling capacitor and 100 Ω differential termination. With symmetric differential excitation, one terminated 50 Ω port sees half the differential receiver voltage.

1. Starting at the first sample in that window, compute `C = Σ[w·x·exp(−j2πft)] / Σw` at 200 kHz. The 160,000 samples span 40 cycles. Using the periodic four-term Blackman–Harris window gives `Cᵢ = (-0.344651 − j0.397710) A`. The peak is `2|Cᵢ| = 1.05254 A` and the RMS amplitude is `√2|Cᵢ| = 0.744255 A`.
2. Apply the same coefficient to the one-port voltage. `Cᵥ = (28.6497 − j17.5656) µV` and `Cᵥ/Cᵢ = (-10.4280 + j62.9997) µΩ`. The magnitude is 63.8569 µΩ.
3. The port receives `0.744255 A × 63.8569 µΩ = 47.5258 µV RMS`, or **33.539 dBµV** relative to 1 µV. An independent AC bridge-current injection gives 47.4693 µV and 33.528 dBµV.

The detailed receiver window ends at 0.800 ms. Mean J2 in that case is 12.0421 V, and splitting the 40 cycles into halves changes the 200 kHz tone by 0.009 dB. The separate regulation run uses a 40 ms loaded interval. The independent 39.8–40.0 ms bridge-current record gives 0.780107 A RMS at 200 kHz. Applying the same port transfer gives 33.947 dBµV as a source-waveform cross-check. This warmed waveform comes from the earlier electrically equivalent deck. The board and deck fingerprints are in the data index.

The group's Class B average reference falls from 56 to 46 dBµV on a logarithmic frequency scale between 150 and 500 kHz, stays at 46 dBµV through 5 MHz, then rises to 50 dBµV through 30 MHz. At 200 kHz its limit is 53.611 dBµV, or 479.21 µV RMS. The measured bridge harmonic therefore permits up to 643.88 µΩ of port transimpedance. Layout E produced 89.997 dBµV, so the required attenuation relative to E was 36.387 dB. The routed revision achieved **56.459 dB**, leaving **20.072 dB** at that frequency. First routed F produced 33.748 dBµV.

| J1, 5 A load | Nominal 200 kHz tone | Smallest full-band FFT margin | Limiting frequency |
|---:|---:|---:|---:|
| 40 V | 22.481 dBµV | 5.592 dB | 1.428 MHz |
| 50 V | 31.456 dBµV | 6.705 dB | 1.224 MHz |
| 60 V | 33.539 dBµV | 4.167 dB | 1.836 MHz |

The smallest sampled margin is **4.167 dB at 1.836 MHz**, at 60 V and 204 kHz clock. The first routed board recorded 3.893 dB at 1.836 MHz. At each input the switched model ran twice, at nominal and at the limiting passive-sweep corner. The six records contain 35,472 in-band FFT bins, including those between switching harmonics. Each sampled window spans 40 clock cycles. This is a differential-mode simulation against the report reference. Common-mode emissions and the hardware receiver bandwidth and detector require a separate measurement.

LCON1 is 1.5 µH ±15% with 43.24 MHz typical self-resonance. The limiting switched replay used 1.275 µH, 2.034 mΩ winding resistance at 125 °C, 4.587 pF across the winding and 12.46 nH common film-return inductance. Including each damper and its copper, the film branches were 59.62 / 59.68 / 60.60 mΩ with 60.68 / 61.86 / 63.03 nH on the inductance-matrix diagonal. The frequency-domain search predicted 4.195 dB at this corner. [Actual limiting component values](../../../../../layout-f/results/receiver/limiting_configurations.csv)

[Current and port waveform](../../../../../layout-f/results/receiver/worked_200kHz_60V.png) · [Three-board LISN overlay](../../../../../layout-f/results/receiver/three_boards_LISN.png) · [Complete worked waveform](../../../../../layout-f/results/receiver/worked_window_60V.npz)

## Fitted and shorted damping resistors

Each 10 µF film capacitor has its own 15 mΩ resistor. The 60 V AC comparison holds the source lead, extracted return and mutual inductance, capacitor ESR and ESL, and 1.1281 A DC bridge draw fixed. Only RFD1–RFD3 change. The gain is measured from the source to the bridge bus.

| Local transfer peak | Three 15 mΩ resistors | Three shorts |
|---|---:|---:|
| Main filter mode | 5.209 kHz, +7.879 dB | 5.209 kHz, +7.882 dB |
| Film-bank mode | 24.975 kHz, -6.719 dB | 25.099 kHz, -5.499 dB |

The resistors reduce the main peak by 0.0022 dB and the film-bank peak by 1.220 dB. The full-load sum of `0.015 × Iᵣₘₛ²` for the three resistors is 0.030 µW at 40 V, 0.208 µW at 50 V, 0.312 µW at 60 V. These currents are measured from 39–40 ms before load removal. In the separate 60 V LISN fixture, the 200 kHz component alone accounts for 0.269 µW across the three resistors. [Damping overlay](../../../../../layout-f/results/damping/damped_vs_shorted.png) · [Individual losses](../../../../../layout-f/results/damping/resistor_losses.csv) At 40 V the full 39–40 ms measurement precedes the logged 51.059 ms numerical stop during load return. The load-return assessment uses a separate record.

## Middlebrook impedance separation

The injection port is bridge VIN relative to primary AGND. For `|Z_o|`, zero the upstream AC voltage, retain the lead and input filter, then inject 1 A into the bus. For the converter impedances, perturb the same port by 1 V and define positive current into the converter. For `|Z_N|`, adjust the command until the incremental J2 voltage is zero. For `|Z_D|`, hold the incremental peak-current command at zero with the inner current-mode dynamics active. Holding duty at zero perturbation gives the separate fixed-duty result. Each model retains its operating load.

| J1 | Output nulled | Peak-current command held | Duty held | Both feedback loops closed |
|---:|---:|---:|---:|---:|
| 40 V | 21.85 dB at 5.298 kHz | 21.26 dB at 5.300 kHz | 4.04 dB at 5.232 kHz | 21.31 dB at 5.304 kHz |
| 50 V | 25.89 dB at 5.304 kHz | 25.41 dB at 5.305 kHz | 6.74 dB at 0.967 kHz | 25.45 dB at 5.304 kHz |
| 60 V | 29.88 dB at 5.310 kHz | 29.75 dB at 5.309 kHz | 8.90 dB at 1.177 kHz | 29.77 dB at 5.304 kHz |

Each entry is the minimum `20 log₁₀(|Zconverter|/|Zₒ|)` across the tested plant and filter corners from 10 Hz to one tenth of the oscillator frequency. The closest case is 40 V, 5 A, 204 kHz, duty held. At 5.232 kHz the converter is 2.656 Ω and the filter is 1.667 Ω. With both actual feedback loops closed, the smallest ratio is 19.527 Ω / 1.679 Ω, or **21.312 dB**. The 12 native AC rechecks left at most 2.80e-10 V/V at the nulled output.

The native AC plots mark the closest sampled frequency. The table refines the open-loop minima between samples. The closed-loop input-impedance measurements come from FW7. The [warm-circuit equivalence record](../../../../../layout-f/results/control/warm_equivalence/warm_control_equivalence.json) ties them to FW8 through the unchanged settled control circuit and extracted copper. The other three impedance checks used the FW8 input network.

[Current-command plot](../../../../../layout-f/results/impedance/FW_three_impedances_command.png) · [Fixed-duty plot](../../../../../layout-f/results/impedance/FW_three_impedances_duty.png) · [Closed-loop input impedance](../../../../../layout-f/results/control/closed_input/closed_input_impedance.png)

Comparison sources are Layout E `be2a5f1cc2c4` and first routed F `ef282e032aa6`. The [data index](../../../../../layout-f/results/input_filter/Evidence.csv) identifies the measured decks, CSVs and waveform fingerprints.
