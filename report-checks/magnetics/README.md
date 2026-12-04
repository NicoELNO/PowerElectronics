# Ideal transformer and choke cycles

These three original Group 15 ngspice decks are the M2 cases in Appendix E.3 of the final report. Each applies complementary 100 kHz bridge commands, models a 14:5:5 transformer with 519.4 µH magnetizing inductance and uses a constant 12 µH output choke at 12 V. They illustrate the signed primary voltage and choke ripple at 40, 50 and 60 V. Figure 3.12 uses the routed power stage and bias-dependent choke model.

Run from the `report-checks` directory with ngspice 47 on the path. Separate working directories preserve each case’s `trace.txt`.

```sh
for vin in 40 50 60; do
  mkdir -p "build/magnetics/$vin"
  (cd "build/magnetics/$vin" && ngspice -b -o ngspice.log "../../../magnetics/balanced_$vin.cir")
done
```

All three runs reached 30 µs. Their ideal choke-current swings over the final 10 µs were 0.800, 1.640 and 2.200 A peak-to-peak, respectively. The regulated magnetic-design simulations used in Table 3.11 include switching and conduction losses and are indexed under M1 in the original `Group15_ngspice.zip` appendix.

## Regulated ripple and magnetic losses

The [three regulated ETD34 circuits](regulated/) are the M1 cases used for the nominal 5 A ripple in Table 3.11. Each circuit expects Group 15’s TL431 adaptation named `d9031eb12ca21c.lib` (SHA-256 `d9031eb12ca21c96e4bfcf49361e33feb59ba15549b56b4647a9f732ff92feaf`). Obtain it from `assets/` in an authorized copy of the `Group15_ngspice.zip` appendix. In the following commands, start in `report-checks` and set `MODEL` to the local path of that file.

```sh
mkdir -p build/regulated
cp magnetics/regulated/*.cir magnetics/regulated/.spiceinit build/regulated/
cp "$MODEL" build/regulated/d9031eb12ca21c.lib
(cd build/regulated && for vin in 40 50 60; do
  ngspice -b -o "run-$vin.log" "release_damped_trim_${vin}V.cir" || exit 1
done)
```

Each binary raw file contains `i(lout)`. The published peak-to-peak values over the final ten 100 kHz bridge periods are 0.522, 1.480 and 2.124 A.

The [ETD29/ETD34 comparison](core_comparison.csv), [time-step cross-check](core_crosscheck.csv) and [14:5:5 versus 11:4:4 winding trials](winding_trials.csv) are the original magnetic-sizing results. For the 60 V ETD34 driver case, 0.170 W core loss and 0.483 W winding loss give 1.137 W after the report’s allowances. The [separate low-inductance choke calculation](choke_thermal.csv) gives 0.310 W after allowances and 57.4 °C at 40 °C local ambient with 56 K/W thermal resistance (Table 3.10).
