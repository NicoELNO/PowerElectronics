# Fitted isolated feedback response

The [Chapter 5.6 plot](fitted_compensator.pdf) shows the gain and phase of the isolated feedback circuit at 50 V input and 5 A output, with RF7 = 28.7 kΩ and CF1 = 11 nF. The PLECS curve is calculated by dividing the complex fitted return ratio by the complex plant transfer at the same frequency. The ngspice curve is obtained by driving J2 directly with a 1 V AC source about 12 V DC, holding the precision trim at its operating point and observing the negative of the returned command voltage.

At the fitted loop's 954.0 Hz crossover, the PLECS feedback response is +2.18 dB and −21.39°. The direct ngspice feedback response is about +2.20 dB and −21.38°. [PLECS data](plecs_feedback.csv) · [ngspice data](ngspice_feedback.csv)

## Reproduce from a checkout

Install Python 3, NumPy, Matplotlib and ngspice. Run this from the repository root with ngspice on the executable search path.

```sh
python3 plecs/voltage-loop-crossover/feedback/plot_fitted_compensator.py plecs/voltage-loop-crossover loop-replay/50V --out replay-output
```

The script uses the two published PLECS sweeps and the [50 V AC circuit](../../../loop-replay/50V/case.cir), checks the DC bias and writes the two complex CSVs, the graph PDF and a PNG preview to `replay-output/`. To repeat the periodic PLECS sweeps, follow the [native model instructions](../README.md) first.
