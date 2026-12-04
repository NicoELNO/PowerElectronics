# Settled feedback on Layout F

FW8 `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab` uses WIMA MKS2B041501E00JSSD, 1.5 µF ±5%, for primary soft start. FW7 `e0b913b8702aaf28708b46cafd2b1cc957a9cafc72af69432cf089e0306b8400` specified 2.2 µF ±10% at CC14. The copper and lands match, including both CC14 pins. All other fitted parts match. FW8 also corrects the descriptive RP1 trim note to the 37,999.50 Ω value used in both simulation populations.

Fresh extraction gave identical numerical power/filter parameters, and all 30 regenerated AC seed decks match byte for byte. At all 19,926 settled power-stage operating points the command is 1.810–2.242 V. The simulated soft-start equilibrium is 5.050000 V. The smaller input to the PWM command limiter is therefore VCOMMAND, with at least 2.808 V clearance. Changing CC14 gives zero first-order change in the warm plant, fast loop, slow loop and converter input impedance.

RF7 is 28.7 kΩ and CF1 is 11 nF. The command node has two series branches, 715 Ω with 15 µF and 475 Ω with 51 nF. CP2 is 100 nF. RF1 stays at 38 kΩ. The 50 V, 5 A room trim gives RP1 = 37,999.50 Ω at all three inputs.

| J1 | Fast crossover | Fast phase margin | Slow crossover, fast closed | Slow phase margin | LED current, typical / weak, 5 A | Smallest closed-input impedance separation |
|---:|---:|---:|---:|---:|---:|---:|
| 40 V | 931.8 Hz | 70.69° | 3.800 Hz | 92.83° | 0.833 / 1.868 mA | 21.31 dB at 5.304 kHz |
| 50 V | 955.1 Hz | 71.09° | 3.800 Hz | 92.83° | 0.855 / 1.923 mA | 25.45 dB at 5.304 kHz |
| 60 V | 974.3 Hz | 71.33° | 3.800 Hz | 92.83° | 0.874 / 1.971 mA | 29.77 dB at 5.304 kHz |

The nominal loop uses the 16 kHz optical model at 25 °C and 5 A. The finite input-impedance calculation includes both feedback loops and the terminated input filter. The separation column gives the minimum over the input and optical corners.

The purchasing-component sweep spans 47.086–74.604° over 40,649,040 model evaluations. Re-solving both ends for each input with the physical component values, independent CF2 limits and room/high reference models gives 46.968–74.610°. The acceptance band is 45–75° for the fast loop.

The 50 V, 5 A switched injection measures 937.6 Hz and 70.80°. The source simulation used 1.5 µF for CC14 with SS already charged. Both rebuilt FW8 polarities have the same executable circuit, libraries and optical bias. Each run reached 12.5 ms with the latch clear.

## Compensation and load return

Both networks use the same routed plant, LED transfer curve and warm J2/current-command bias. Recovery below comes from the matched nonlinear averaged runs with a 5 A load removed for 4 ms and restored. It requires J2 to stay within 11.88–12.12 V for at least 100 µs.

| J1 | Optical case | Released fast Hz / phase margin | Revised fast Hz / phase margin | Released recovery | Revised recovery |
|---:|:---|---:|---:|---:|---:|
| 40 V | Room, 16 kHz pole | 2748.8 Hz / 77.45° | 931.8 Hz / 70.69° | 1.55 ms | 10.40 ms |
| 40 V | Weak, high reference, 5 kHz pole | 1488.8 Hz / 68.74° | 549.8 Hz / 62.85° | 2.07 ms | 5.78 ms |
| 50 V | Room, 16 kHz pole | 2824.5 Hz / 77.89° | 955.1 Hz / 71.09° | 1.54 ms | 7.08 ms |
| 50 V | Weak, high reference, 5 kHz pole | 1512.0 Hz / 68.97° | 557.7 Hz / 63.29° | 2.06 ms | 3.68 ms |
| 60 V | Room, 16 kHz pole | 2886.8 Hz / 78.15° | 974.3 Hz / 71.33° | 1.53 ms | 4.45 ms |
| 60 V | Weak, high reference, 5 kHz pole | 1534.1 Hz / 69.05° | 565.3 Hz / 63.54° | 2.06 ms | 3.89 ms |

The revised compensation meets the specified phase band. Its lower crossover increases the recovery time in all six matched cases.

Vishay’s order code is 4N35-X006. Its guaranteed minimum DC CTR is specified at 10 mA LED current and 10 V collector-emitter voltage. The lower installed currents and roughly 2.15–2.18 V at full load use datasheet typical curves and a 5–30 kHz pole sweep. The datasheet gives no guaranteed incremental gain or bandwidth at this bias. [Vishay data sheet 83717](https://www.vishay.com/docs/83717/4n35x.pdf)

Startup, discharge and fault reset engage the soft-start state. Their FW8 results are separate. The published figures retain the source simulation identity. The matched compensation and matched load-return tables compare bandwidth and recovery independently.
