# Full-load power accounting

The reported efficiency is a board-level estimate at 5 A. The gate-drive source is 13 V. The estimate excludes external test leads and fan power.

## What the simulations measure

* **Layout E**, 450–550 µs. The archived stage uses a 20 mΩ external lead, 100 nH test-lead inductance, a 10 mΩ contact inside the board boundary and the earlier RF3 = 820 Ω feedback. The endpoint replay measures average J1 and J7 input powers, average J2 output power, old RF1/RF3 supply demand and the change in stored energy. It checks the original log and closes the external lead balance independently. The E report priced the later feedback and complete input circuitry.
* **Revised F**, 700–800 µs. The detailed stage uses the driver models, switch gate/terminal waves, extracted power paths, capacitor ESR and the three film dampers. The pass through the short simulation window can move stored energy, particularly in the 2.39 mF output bank. Positive storage rate is energy accumulated. Stage dissipation equals J1 + driver J7 − J2 − storage rate. The energy script lists its main capacitor/inductor terms, including film-branch magnetic coupling. Internal semiconductor charge and small reactive parts outside this list are part of the window uncertainty.
* **Revised F**, 39.9–40.0 ms. The two-loop switched simulation delivers a directly observed J1 connector power and J2 load power at 5 A. It uses behavioral bridge switches. Its J7 figure comes from the separate detailed driver model plus the support-current estimate below. The file `regulated_terminal_crosscheck.csv` shows their sum and ratio. It is an independent check on the model ports, with no inherited E correction.

The original 40 V run completed these intervals and later stopped at 51.058721 ms during load restoration. Its 114 pre-event measurements are matched to the time bounds in the native netlist and log in `results/regulated-40-pre-event`. The output-rise and return assessment uses separate evidence. For this interrupted run the uniform waveform writer held its last sample through the requested stop. Only samples through the solver's actual stop carry transient information.

## How the E budget is transferred

Group 15's *Power Electronics 1: Final Report*, Tables 7.4–7.5, gives the following 5 A allowances in watts. The rows were published to three decimal places.

| Published Layout E row | 40 V | 50 V | 60 V |
|---|---:|---:|---:|
| J7 including gate drive | 1.934 | 1.889 | 1.857 |
| Input bypass, reverse blocker, bleeder and firmware proof | 0.540 | 0.724 | 0.975 |
| Secondary feedback and precision circuit | 0.295 | 0.297 | 0.298 |

The E remainder starts at its published total loss minus the actual storage-corrected E stage loss. Each of the three rows above is then removed net of the portion already present in the E stage. Those portions are the gate-supply measurement, onboard 10 mΩ contact, and RF1/RF3 input draw at J2. The remainder carries the group's other magnetic and device corrections and uncertainty in its historical budget.

The revised total adds the retained remainder, the new storage-corrected stage, the unmodeled J7 loads and the unmodeled front-end loads. Its complete physical feedback network draws from J2 in the new native stage. The input choke, new bypass MOSFETs, fixed 45 mV reverse-block allowance, film damping, secondary feedback and bridge driver power are already present at the relevant ports.

J7 includes measured driver power and the controller-output currents through RA9 and RA10, both 680 Ω. It adds 62 mA of retained support from §5.5.1 and 29.631 mA for the replacement bypass drive. The 62 mA comes from 128 mA minus the former 14 mA relay LED and the 52 mA driver/gate budget that the detailed driver measurement replaces. The UC3825A supplies the feedback pullup from its internal 5.1 V reference. The main ledger keeps that inside the controller allowance. A separate sensitivity adds 13 V times the measured RF4 current if it is entirely additional. The model's ideal 5.1 V source is never treated as another board input. [UC3825A electrical characteristics, §§6.3–6.4](https://www.ti.com/lit/ds/symlink/uc3825a.pdf)

The additional high-voltage loads use the measured RMS voltages at VIN_RAW after LCON1 and FILTER_PA before LFIL1. RB3 dissipates the raw voltage squared divided by 10 kΩ. The firmware connects its proof load for eight ticks per 56 ticks. The physical RB4/RB5 pair and QB2 are modeled as 1,028 Ω when enabled. The RS3/RS4 raw-input divider adds a continuous 147 kΩ load. The LTC4359 bias uses its typical 12 V in-regulation currents extrapolated to the measured DC rail. The INA149 input network uses 200 kΩ common-mode impedance and a 2.5 V reference. The estimate uses RMS as a DC proxy for the two small bias loads. These additions omit the minor change in upstream copper dissipation caused by their own currents. [LTC4359, electrical characteristics and plot G01](https://www.analog.com/media/en/technical-documentation/data-sheets/LTC4359.pdf) · [INA149 supply and input characteristics](https://www.ti.com/lit/ds/symlink/ina149.pdf)

The estimated total at J1 is regulated J2 power plus total board loss minus the estimated J7 power. The difference from the directly observed J1 power in the 40 ms behavioral-switch model combines the detailed-minus-long stage loss, the retained E correction and the added high-voltage loads. The output records each contribution. Both calculations use the same separately allocated J7.
