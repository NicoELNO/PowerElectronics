# Plant and fitted Type II crossover

This is the [editable PLECS model](Layout_F_voltage_loop.plecs) behind the Chapter 5 plot comparing the uncompensated plant and the fitted Type II loop. The operating point is 50 V input, 12 V output and a constant 5 A load. The inner peak-current loop stays active, and the slow J2 trim is held at 2.627 V. The two small-signal pickups are shown in the [schematic](figures/Layout_F_voltage_loop_schematic.pdf).

| PLECS response | 0 dB crossover | Phase at crossover | Loop phase margin |
|---|---:|---:|---:|
| Plant, J2 voltage divided by the driven command | 741.61 Hz | −88.01° | — |
| Fitted loop, negative returned command divided by the driven command | 954.00 Hz | −109.19° | 70.81° |

Both traces use the same DC bias and drive point. Dividing the complex fitted return ratio by the complex plant gain gives the gain and phase of the isolated feedback network at each common frequency. The [fitted feedback plot and replay script](feedback/README.md) compare that quotient with direct ngspice injection into the biased TL431/4N35 circuit. The fast loop uses RF7 = 28.7 kΩ, CF1 = 11 nF and a nominal 16 kHz optical pole. [Annotated plot](figures/Group15_Layout_F_PLECS_Bode_annotated.pdf) · [Complex plant data](results/plant.csv) · [Complex fitted-loop data](results/fitted.csv)

## Repeat the sweeps

1. Open `Layout_F_voltage_loop.plecs` in PLECS Standalone. The original run used version 5.0.10.
2. Under **Simulation → Simulation Scripts**, run **Compare plant and fitted loop**. The periodic AC sweep uses a 2 mV peak command injection, one 10 µs bridge period and 33 frequencies spanning 100 Hz to 10 kHz.
3. To inspect the two saved curves without recomputing, open **Simulation → Analysis Tools → Voltage loop comparison → Show results**. Load the [saved native traces](results/Layout_F_Bode.trace) in the Bode window.
4. To regenerate the complex CSVs, open PLECS Standalone, enable its RPC interface on localhost port 1080, and run the following command from this directory. The supplied Python script uses the standard library and calls the supplied Octave script inside PLECS.

```sh
python3 reproduce.py
```

Crossover is interpolated between adjacent samples using gain in dB against log frequency. The [calculated crossings](results/crossover_summary.csv) and [native PLECS cursor readings](results/PLECS_cursor_crossovers.csv) agree to the displayed precision. The [run record](results/measurements.json) gives the measured bias, sweep endpoints and SHA-256 of the native model.
