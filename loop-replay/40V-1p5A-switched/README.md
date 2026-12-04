# Switched fast-loop check at 40 V and 1.5 A

This is the signed time-domain test of the lowest phase-margin corner in the final board's fitted-component sweep. Both ngspice runs completed the full 6.10 ms. Over the 2.1–6.1 ms measurement interval, they give **2.165 kHz crossover and 51.14° phase margin**. The first and second 2 ms halves give 51.22° and 51.06°. The [sampled model at the same corner](catalogue_endpoint.json) gives 2.218 kHz and 46.97°. The switched test clears the 45° criterion by 6.14° under the stated device and component assumptions. [Frequency response by tone and window](switched_corner_response_matched.csv) · [Window results and operating-point checks](summary_matched.json)

The two decks use opposite signs of a six-tone injection between the loaded optocoupler command and the drive input. Each tone has a 2 mV peak amplitude. Subtracting the negative-injection waveform from the positive-injection waveform suppresses the unperturbed switching waveform. For each frequency the signed return ratio is the negative ratio of the resulting complex command voltage to the complex driven voltage. Crossover is interpolated in decibels against log frequency. The phase margin is 180° plus the unwrapped phase at that crossing.

The measurement holds the J2 precision trim at 2.11654 V and keeps peak-current control active. The 8 Ω load draws 1.5 A at 12 V. The two decks use the same component values, warm-start conditions and ngspice solver settings. The optical model uses the 0 °C device curve with a 1.6 room-temperature CTR anchor and a 5 kHz pole. The TL431 uses the room reference and the deck temperature is 27 °C. These choices reproduce the low-bandwidth device assumed in the limiting sampled-model row. The [catalogue endpoint table](../native_catalog_bounds.csv) identifies the sampled-model comparison by its 40 V, 1.5 A, 196 kHz, room-reference row with CF2 = 476.124 pF and a 5 kHz optical pole. The fitted nominal RF7 and CF1 are 28.7 kΩ and 11 nF. Their corner values in the deck are 28.800737 kΩ and 10.41535 nF.

The switched model uses a 196 kHz rectified clock, a nonlinear output choke with 13.2 µH local inductance, 675.22 µH magnetizing inductance, 80% output capacitance and half nominal ESR. The sampled model represents command transport with a 400 ns delay. In the switched model the shunt filter, comparator, gate and commutation set the timing directly. Each run uses a 45 ns maximum internal step and 125 ns exported step. The [matched positive deck](matched_plus/case.cir) and [matched negative deck](matched_minus/case.cir) differ only in the injection sign.

## Repeat the signed injection

Install ngspice and Python 3 with NumPy. From the repository root, run

```sh
python3 loop-replay/40V-1p5A-switched/replay.py --out corner-replay
```

The runner executes both decks in temporary directories, scores their common time windows, and saves the frequency response, operating-point checks and solver logs in `corner-replay/`. To score existing captures instead, pass `--from-runs PATH`, where `PATH` contains the two signed deck directories with their `uniform.dat` and `run.log` files.
