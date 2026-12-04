# Reading the 40 V return

The load returns to 5 A at 44.00125 ms on the original simulation clock. The plot and tables use this instant as zero. They identify Layout FW8 by the SHA-256 digest of the board. The nominal optical model and compensation, RF1 of 38 kΩ, RP1 of 37,999.50 Ω and the upper-clamp branch of 47 Ω are retained. The native ngspice deck uses 27 °C for room temperature.

The J2 and overload-latch traces come from switched runs. The gate trace before the accepted continuation comes from the same detector circuit driven by the previously captured J2. The blue gate trace comes directly from the fresh switched simulation, using the NMOS gate voltage relative to its source. The hash receipt and accepted overlap specify the join. The last real adaptive sample gives the new native endpoint.

The main figure uses the released winding representation with its original transient card, whose requested end was 13.00 ms after load restoration. The addendum's engineering observation target was 20.00 ms. The Norton-winding sensitivity is scored independently against the original primary trajectory. Its quantitative comparison against the archived later relay pulses is reported separately. The two fresh runs are never joined to each other.

The two J2 thresholds are 11.88 V and 12.12 V. Each crossing time is linearly interpolated between the two native or archived samples straddling that threshold. The duration in the last interval uses its actual entry and exit, or the end of observation while J2 remains inside. The historical 100 µs convention is reported separately. An output that briefly re-enters during a clamp cycle can satisfy that convention. The spacing between successive gate pulses and the time observed after the final pulse help distinguish this from a recovery that lasts through the entire recorded tail.

OV pulses use the model's nominal 2.8 V gate threshold. The overload latch uses 2.5 V for logic high. The gate and latch tables identify their signal independently. A solver stop shortens the observation. A physical upper-clamp pulse is established by its gate waveform and its effect on J2. Those two events can occur within the same simulation.

The pulse CSV preserves every gate excursion above 2.8 V. It flags those that reach at least half the nominal 12 V gate swing so that brief near-threshold recrossings can be counted separately from full drive pulses.

The compact scoring arrays preserve both native samples on either side of every threshold crossing, every equality boundary and the extrema of each signal in 2 µs bins. The signed timestamps and values are stored as float64. Earlier uniform exports are cropped at their true native solver endpoint before any scoring. No extrapolated sample is used.

To replot and rescore from the addendum directory, use Python 3, NumPy and Matplotlib.

```sh
python scoring/score_return.py --data scoring --out rerun-plots
```
