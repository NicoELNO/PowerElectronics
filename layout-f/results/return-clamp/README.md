# Upper-clamp pulses after the 40 V load return

Layout FW8, 40 V at J1, 5 A restored after 4 ms open circuit, room optical model, 16 kHz optical pole and 37,999.50 Ω RP1. Board SHA-256 begins `ed334be3f722`. Times below are relative to load restoration.

The switched continuation contains seven J2 peaks between 7.06 and 10.94 ms. Cycle-averaged peak voltage stays between 12.1626 and 12.1639 V. The following troughs fall from 11.976 to 11.956 V. Directly recorded current command falls to 65–70 mV on every peak. The overload latch stays clear. This diagnostic uses the last authentic sample of this continuation, 11.39154 ms after restoration.

Replaying the exact window detector, TL431, optocoupler and compensation against recorded J2 resolves the unrecorded gate current path. The upper MOSFET turns on at 12.1640–12.1648 V and turns off at 12.1196–12.1198 V. Each pulse lasts 17.4–17.6 µs. Its FB_K pull-down current peaks at 34.3–35.3 mA, and the 4N35 LED peaks at 15.8–16.5 mA. The separately measured pre-event LED bias is 0.833 mA at this line and load. Replayed VCOMMAND agrees with the switched capture to 3.58 mV RMS and 62 mV maximum, with the largest differences at the switching edges. The slow servo agrees to 0.28 µV RMS.

The matched averaged plant also shows growing peak-to-trough excursions while the upper gate fires. After its sixth firing near 10.38 ms, the next output peak reaches 12.080 V and the gate stays low. In the switched record, CF3 rises from 1.836 to 1.918 V over the seven peaks and the slow servo rises from 2.465 to 2.497 V. The repeated peaks show upper-clamp action during state recovery. Sustained switched settling, and the possibility of persistent relay cycling, must be judged from the longer load-return record.

The last two complete switched cycles average 12.0492 and 12.0486 V. The slow servo rises by 2.68 and 2.78 V/s over those cycles. A stationary relay cycle would have to return the integrating state to its starting value on every cycle.

The optical model uses the fitted LED-current curve, a 16 kHz pole and a static collector-voltage saturation term. At about 16 mA LED current and 65 mV minimum collector voltage, the optocoupler enters deep saturation. The model approximates its response there. Device-to-device storage time during this pulse has no independent calibration in this simulation.

The two original waveform exports are stored losslessly in `source/waveforms.npz`. The manifest identifies the full circuit, model, waveform and log hashes. The native log records the true solver endpoint. The uniform exporter continued past the stop and the scripts discard those extra samples. `observed_40V_recovery_cycles.csv` contains 5 µs cycle means from each model. `result.json` contains the separate, sub-microsecond-resolution gate transitions from the driven controller replay. `controller_state_54ms.json` gives the hidden and directly reconstructed state at the carrier-aligned continuation point.

From this directory, rerun with Python, NumPy, SciPy, Matplotlib and ngspice 47.

```sh
python reproduce.py --ngspice /path/to/ngspice --out rerun
```
