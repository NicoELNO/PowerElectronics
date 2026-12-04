# Layout F simulations in PLECS

The six models in `models/` cover the original Appendix E.1 checks. The [voltage-loop crossover model](voltage-loop-crossover/README.md) includes the two PLECS pickups used for the plant and fitted Type II comparison in Chapter 5. Open them in PLECS Standalone. The control and protection code is embedded in the models' C-Script blocks. The fast-loop sweep uses the standard PLECS Loop Gain Meter.

The [power-stage schematic](models/Group15_Layout_F_Power_Stage.plecs) shows the path from J1 through the input filter, full bridge, 14:5:5 transformer, rectifier and output choke to the load at J2. It uses a 2.4 Ω load. The four checks below use dedicated models. All values are simulated.

![Layout F power-stage schematic](figures/Group15_Layout_F_Power_Stage.png)

## Reproduce the report figures

Use the saved variable-step Radau solver, 400 ns maximum step and relative tolerance of `1e-6`. In the load-return and overload models, set `dt` in the model's initialization commands. It sets the controller update interval independently of the solver step.

| Report figure | Model and settings | Result |
|---|---|---|
| 7.4 and 4.14 · Bridge ripple and input spectrum | In the [5 A power-stage model](models/LayoutF_FW8_5A_Power.plecs), set `Vin` to 40, 50 and 60 V in turn. Run to 16 ms. For ripple, plot primary voltage and choke current over the last 30 µs. For the spectrum, sum Q1 and Q3 currents over the last 200 µs at 60 V and use RMS harmonic amplitudes. | The model replays the settled ngspice gate fractions of 0.932350, 0.735461 and 0.610341 at the three inputs. At 60 V its constant 12 µH choke gives 2.085 A peak-to-peak, compared with 2.435 A in ngspice. The PLECS 200 kHz bridge-current harmonic is 0.78669 A RMS. [Waveforms](figures/three_bridge_periods.pdf) · [Spectrum](figures/bridge_current_fft.pdf) |
| 7.5 · 40 V load return | In the [load-return model](models/FW8_40V_Independent_Return.plecs), change `dt` from 50 ns to 6.25 ns. Run to 65 ms. The 5 A load disconnects at 40.00125 ms and returns 4 ms later. Measure from restoration until J2 last enters the 11.88–12.12 V band. | PLECS gives 13.23 ms and the equivalent-winding ngspice run gives 12.85 ms. The original switched ngspice trace ends at 11.392 ms after restoration. [Load-return overlay](figures/Load_return_overlay.pdf) |
| 7.6 · Fast voltage loop | At 50 V and 5 A, run the saved **Fitted fast loop** AC Sweep in the [command-sweep model](models/FW8_50V_Command_Sweep.plecs). It holds slow trim fixed, uses a 10 µs periodic operating point and injects 0.002 at the command node. The sweep has 21 points from 100 Hz to 10 kHz and extra points every 25 Hz from 800 to 1200 Hz. Read the phase margin at the downward 0 dB crossing. | The fitted PLECS loop crosses at 954 Hz with 70.81° phase margin. The switched ngspice comparison gives 938 Hz and 70.80°. [Loop-gain overlay](figures/Type_II_overlay.pdf) |
| 7.7 · 40 V overload | In both the [constant-inductance](models/FW8_40V_Screened_Overload.plecs) and [nonlinear ETD29](models/FW8_40V_Screened_Overload_Flux.plecs) models, change `dt` from 6.25 ns to 3.125 ns. Keep the saved 40.034 V source. Run to 9 ms. At 5 ms the load changes from 5 A to 1.20 Ω over 1 µs. Read peak choke current up to latch assertion. | The constant and nonlinear PLECS models give 7.972 A and 7.978 A respectively. Matched ngspice gives 7.941 A. The design limit is 8.50 A. [Overload comparison](figures/40V_overload_comparison.pdf) |

The PDF overlays combine the group's saved PLECS and ngspice results. Running a native model gives its PLECS response. The individual overload waveforms are available for the [constant choke](figures/Overload_40V_constant_L.pdf) and the [nonlinear choke](figures/Overload_40V_nonlinear_L.pdf). The 40 V load-return plots show the effect of using [25 ns](figures/return_25ns.png), [12.5 ns](figures/return_12.5ns.png) and [6.25 ns](figures/return_6.25ns.png) controller updates.
