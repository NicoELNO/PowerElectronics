# Power Electronics 1 · Group 15

**Voltage Regulator Module for AI Processors** is a 60 W isolated full-bridge converter. It takes 40–60 V DC and supplies 12 V at up to 5 A. **Layout F (FW8)** is the final routed board used in the report. The report is a standalone PDF. This repository provides the editable KiCad project, simulation circuits and figure data for readers who want to reproduce the results.

[Open the schematic (PDF)](layout-f/Views/Schematic.pdf) · [See the annotated PCB](layout-f/Views/Annotated_layout.pdf) · [Browse the assembly BOM](layout-f/CAD_verification/Procurement/Purchasing_BOM.csv) · [Download the verification package](https://github.com/NicoELNO/PowerElectronics/releases/tag/layout-f-fw8)

![Layout F component placement, viewed from the top](layout-f/Views/Assembly_top.png)

## Where to look

| To review | Files |
|---|---|
| PCB, schematic and mounting | Open [Group15_FullBridge.kicad_pro](layout-f/KiCad/Group15_FullBridge.kicad_pro) in KiCad 10 with its standard libraries installed. The [project folder](layout-f/KiCad) includes the schematic sheets, board, local footprints, symbols, and 3D models. See the [heatsink and winding drawings](layout-f/KiCad/assembly) and [bottom assembly view](layout-f/Views/Assembly_bottom.png). |
| ngspice circuits and original results | [Simulation sources](layout-f/simulator), [native operating cases](layout-f/results/native_cases), [PCB parasitic extraction](layout-f/extraction), and [results by test](layout-f/results). The [annotated results table](report-checks/fw8_results.csv) includes the 40 V load-return addendum in the Note column. The [original comparison table](layout-f/results/comparison/Comparison.csv) records the first run. |
| Control-loop response | [Ngspice loop replay](loop-replay/README.txt) reproduces the three nominal line-voltage sweeps and the separate switched-injection check used for Figure 5.11. |
| Load return at 40 V | [Run notes and overlay](load-return-40V/00_README.md), [waveform data](load-return-40V/results/waveform_for_plot.csv) and [rerun instructions](load-return-40V/REPRODUCE.md). |
| Independent PLECS checks | [Six native models, run settings and overlays](plecs/README.md) for ripple, load return, loop gain and overload. |
| Reproduce tables and report figures | [Report checks](report-checks/README.md) include the magnetic waveforms, PCB inductance extraction and the 4.7 / 6.8 / 10 µH input-filter comparison. |
| Earlier design choices | [Earlier ngspice studies (ZIP)](https://github.com/NicoELNO/PowerElectronics/releases/download/layout-f-fw8/Group15_ngspice.zip) contains the transformer, output filter and controller comparisons from the mini-reports. Use the Layout F files above for final-board performance. |

## Three results to compare

All values below are simulated. The links show the waveforms and the conditions used for each comparison.

| Operating point | ngspice | PLECS |
|---|---|---|
| [60 V, 5 A, choke ripple](plecs/figures/three_bridge_periods.pdf) | 2.435 A peak-to-peak | 2.085 A peak-to-peak with a constant 12 µH choke |
| [40 V, return to 5 A](plecs/figures/Load_return_overlay.pdf) | 12.85 ms to settle within 12 V ±1% in the winding-equivalent run. The original switched run stopped at 11.39 ms. | 13.23 ms |
| [50 V, 5 A, fast-loop crossover and phase margin](plecs/figures/Type_II_overlay.pdf) | 938 Hz and 70.80° from switched injection | 954 Hz and 70.81° |

## Run the checks

From the repository root, use Python 3.12 and ngspice 47 on your path. These commands check the released design files, run the 60 V plug-in and short 50 V switched cases, then verify the separate load-return addendum.

```sh
python3 layout-f/reproduce.py --verify-only
python3 layout-f/reproduce.py --smoke
python3 load-return-40V/check_addendum.py
```

To re-score the complete saved simulation set, install the recorded Python dependencies in a virtual environment and restore the large waveform files. The download is 263 MB. The restore step checks each capture against its recorded SHA-256.

```sh
python3 -m pip install -r layout-f/requirements.txt
python3 tools/get_waveforms.py
python3 layout-f/reproduce.py --captured
```

If you already downloaded the [routed verification ZIP](https://github.com/NicoELNO/PowerElectronics/releases/download/layout-f-fw8/Group15_Layout_F_Final_Routed_Verification.zip), pass its path to `tools/get_waveforms.py --archive`. Full solver reruns and individual test groups are described in the [simulation guide](layout-f/REPRODUCTION.md). The repository runner handles Windows and Unix line endings when comparing two regenerated text summaries. It verifies the original release files byte for byte.

The final PCB SHA-256 is `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab`. Third-party component models retain their original notices. The [Würth model attribution and footprint sources](layout-f/simulator/sources/Layout_FW/Manufacturer_and_model.md) identify the source geometry and its alignment on the PCB.
