# Layout F (FW8) — 40 V nominal load return

**Group 15 · 4 December 2026.** This addendum accompanies the previously distributed `Group15_Layout_F_Final_Routed_Verification.zip`. Both switched runs use the released 28.7 kΩ / 11 nF fast-loop compensation, RF1 of 38 kΩ, and the frozen RP1 of 37,999.50 Ω. The simulated temperature is 27 °C. All tabulated times start when the 5 A load returns, at 44.00125 ms on the original clock.

| Switched model | Last J2 entry into 11.88–12.12 V (ms) | Continuous time inside through end (ms) | Last valid sample (ms) | J2 at end (V) | Last clamp release (ms) | Gate assertions above 2.8 V | Max overload latch (V) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Exact released model | 10.961343 | 0.430198 | 11.391541 | 12.077796 | 10.961543 | 7 | 0.000 |
| Equivalent winding equations | 12.853778 | 7.146222 | 20.000000 | 12.040734 | 11.581981 | 10 | 0.000 |

**Exact released model.** The replay reproduced the original step count (3,748,389), final timestamp and numerical stop. J2 last crossed down through 12.12 V at 10.961343 ms. After the seventh overvoltage-assist pulse, the gate was off for 0.429998 ms before ngspice stopped at node `fbref` with a “timestep too small” error. The preceding three pulse intervals were 0.614, 0.627, 0.619 ms. The record ends too soon to establish that those pulses had ceased.

**Winding-equivalent run.** This separate run started from the same saved 49 ms initialization. It matched the original switched run over their common pre-clamp interval. Later clamp pulses shifted relative to the exact released deck. This run reached the requested 20.000 ms endpoint. J2 stayed in band for the final 7.146222 ms, and the gate stayed off for the final 8.418019 ms. Eight full gate-drive pulses occurred. The ten gate assertions in the table include two short (77 ns and 84 ns) crossings during the transition at 8.431 ms.

The overload latch stayed clear in both simulated records. The results support keeping the fitted compensation for this nominal case. Use the exact-model endpoint and the separate equivalent-model result as labelled when discussing recovery.

The combined figure gives J2, clamp gate-to-source voltage and overload latch on the same clock. `results/` contains the exact-model waveform and crossing tables. `replicate/results/` contains the longer winding-equivalent case. Each folder includes a spreadsheet-readable waveform. `REPRODUCE.md` gives the commands to rerun ngspice and recreate the figures. `rejected_54ms/` records an attempted later restart whose overlap failed. Its samples are excluded from both reported results.

Board SHA-256 `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab`
