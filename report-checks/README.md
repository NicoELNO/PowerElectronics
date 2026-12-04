# Reproduce the final report

Group 15’s figure data come from the final routed Layout F, board hash `ed334be3f722`. The table and magnetic-design checks also include earlier design stages. The reported currents, noise levels, temperatures and margins are simulation results.

| Report reference | Data or model | Reproduced result |
| --- | --- | --- |
| [Figure 3.12](figures/figure-3-12.pdf) | [Choke currents](figure-data/ch3/) | The 60 V overload reaches 8.260 A against the 8.50 A hot-inductance endpoint. |
| [Figure 4.13](figures/figure-4-13.pdf) | [Cold-plug circuit and charge data](figure-data/ch4/) | Initial charging at 40.5, 48 and 57 V, normalized to 1.25 A. |
| [Figure 4.15](figures/figure-4-15.pdf) | [Receiver, damping and impedance](figure-data/ch4/README.md) | The routed 60 V receiver comes within 4.17 dB of the project limit at 1.836 MHz. |
| [Figure 5.11](figures/figure-5-11.pdf) | [Controller data](figure-data/ch5/) | At 50 V and 5 A, the nominal fast loop crosses at 955.1 Hz with 71.09° phase margin. Signed switching injection gives 937.6 Hz and 70.80°. |
| Section 4.7.1 | [Input-filter candidates](filter-candidates/README.txt) | The 6.8 µH candidate clears the preliminary 6 dB allowance, with 8.38 dB at 196 kHz. |
| Table 6.1 | [KiCad E/F field extraction](table-6-1/README.md) | The Q1/Q4 redistributed-current estimate falls from 50.6 to 43.3 nH. Q3/Q2 falls from 44.6 to 42.8 nH. |
| Tables 3.10–3.11 and Appendix E.3 | [Magnetic design](magnetics/) | Three standalone ideal cycles, three regulated design cases and the original core, winding and thermal comparisons. |

## Run the checks

Start in `report-checks` with Python 3.12 in a virtual environment. The figure scripts use the archived data. The filter screen checks all 162 regenerated rows against the released reference.

```sh
python3 -m pip install -r filter-candidates/requirements.txt reportlab
mkdir -p build
python3 figure-data/ch3/plot_choke.py --output build/figure-3-12.pdf
python3 figure-data/ch4/etsi_pulse.py --output build/charge
python3 figure-data/ch4/filter_verification_plot.py --out build/figure-4-15.pdf
python3 figure-data/ch5/replot_control.py --out build/figure-5-11.pdf
python3 filter-candidates/vendor_crosscheck.py
python3 filter-candidates/report_rows.py
python3 table-6-1/table61.py
```

The charge figure is written to `build/charge/fw8_etsi_final.pdf`. With ngspice 47, the following command reruns six cold-plug transients and regenerates the source CSV. The original acquisition commands for the three 5 A power-stage cases are in the [Chapter 4 instructions](figure-data/ch4/README.md).

```sh
python3 figure-data/ch4/etsi_pulse.py --simulate --output build/charge-spice
```

The standard-library Table 6.1 command above projects the saved signed matrices. The [full mesh rebuild](table-6-1/README.md) uses its own pinned Python environment and can start either from the supplied copper polygons or from KiCad. Four fresh field solves reproduced all eight inductance values to the report's 0.1 nH precision.

The remaining chapter files hold the [bridge extraction](figure-data/ch6/extraction/), [connector-power and thermal results](figure-data/ch7/results/power/), [regulation and load results](figure-data/ch7/results/regulation/) and the [worked harmonic and impedance calculations](figure-data/filter_sources/results/input_filter/Worked_harmonic_and_input_impedance.md).
