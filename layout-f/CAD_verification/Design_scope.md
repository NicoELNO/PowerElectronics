# Group 15 converter, Layout FW8

Open `KiCad/Group15_FullBridge.kicad_pro` in KiCad 10.0.7. Its schematic has twelve sheets. The editable board has four copper layers and an outline of 185.5 × 124.5 mm. The outline contains no routed windows. The PCB SHA-256 is `ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab`.

## Electrical and assembly files

`CAD_verification/Critical_pin_connections.csv` checks 77 sensitive pad assignments against both the schematic export and the native copper. DCON1 has its banded cathode on J1 positive. UB2 senses VIN_RAW at pin 3 and FILTER_PA at pin 2. UBD1 pin 5 returns to the joined bypass MOSFET sources. Each 10 µF film capacitor has its own 15 mΩ series resistor. Both UCC27211A exposed pads connect to PGND_S above RC13, and the TL431 anode returns to isolated SGND.

- `KiCad/BOM.csv` includes the Würth 74436410150 connector choke, the ETD34 transformer and ETD29 choke winding parts, C3 and C7–C10, the two complete heatsink hardware sets and the fitted compensation and clamp components. CC5 is an unpopulated select-on-test position.
- For an assembly quotation, use `CAD_verification/Procurement/Purchasing_BOM.csv`. It retains each engineering entry and adds the selected ordering grade, including the tighter compensation resistors. T1 and L1 use the winding drawings. The calibrated simulation uses RP1 = 37,999.50 Ω at all three input voltages.
- `KiCad/assembly/` contains the heatsink drawings and winding details. The moulded gate-driver bodies are represented by their fabrication outlines in the editor and by maximum-package envelopes in the mechanical check. The native 3D images include the 253 components with installed model references. Mounting holes and copper testpoints are visible in the board geometry.
- `Views/` contains the twelve-sheet schematic, native copper layers, readable top and mirrored underside plots, annotated layouts and both 3D assembly views. The KiCad layer exports retain the original land and trace geometry. The annotated views mark the component positions. A grey board outline distinguishes bare laminate from the area beyond the board.
- `CAD_verification/` contains the netlist, strict KiCad reports, pin-by-pin comparison, isolation witness and mechanical clearances.

## Soft-start and routed changes

The controller soft-start capacitor CC14 is a WIMA MKS2B041501E00JSSD, 1.50 µF ±5%, 50 V. Its 7.2 × 4.5 × 9.5 mm body uses the original 5 mm lead spacing. The layer and drilling files preserve the FW7 routing. See `CAD_verification/Native_equivalence.json` and `CAM_equivalence.csv` for the object and manufacturing comparisons. The qualification sweep uses 1.20–1.80 µF. CP3 retains its original 22 µF specification; see `CAD_verification/Procurement/CP3_and_CC14.md` for the 12 µF lower test corner and purchasing conditions.

The RF8/CF3 and RF9/CF4 branches are on the primary underside. The combination of RF7 at 28.7 kΩ and CF1 at 11 nF uses the existing compensation lands.

UCL1A compares the upper Kelvin divider with the independent LT1634 reference. On overvoltage, QCL1 sinks additional 4N35 LED current through RCL8. UCL1B compares the lower Kelvin divider with the filtered REF5025 output. QCL2 diverts LED current through RCL15 on undervoltage. RCL16 (100 kΩ) and CCL2 (2.2 µF) delay the lower reference during startup. Both FETs sit next to UF2. CP2 is a 100 nF C0G capacitor fitted in 1206 at its original centroid.

The UCL1 circuit and both Kelvin dividers remain on the secondary. The 8 mm rule applies to all secondary conductors, including the unconnected UCL2 lands. The physical negative control deliberately placed 72 pairs of tracks 4.70 mm apart on an isolated copy. The native checker rejected each pair through the primary-secondary rule.

## Physical verification

| Check | Result |
|---|---:|
| ERC / DRC / unconnected / schematic parity | 0 / 0 / 0 / 0 |
| Numbered electrical lands compared against the KiCad netlist | 726 |
| Shortest selected choke-to-resistor model surface gap | 3.533 mm |
| Choke to J1 housing, including metal tails | 2.053 mm |
| Choke to J1 metal faces below the PCB top | 5.900 mm |
| RPRE1 to QBP2, including formed leads | 3.050 mm |
| DCON1 to RBS2 | 1.838 mm |
| Nearest new component to ETD29 conservative body envelope | 1.250 mm |
| Smallest new-component clearance from HS2 airflow corridor | 47.470 mm |
| Minimum gate-driver housing clearance, UG2 to CGL2 | 0.912 mm |
| CC14 fitted body/lead to CC7 on the opposite side, closest native surfaces | 1.600 mm |
| Smallest film-to-film separation | 1.500 mm |
| Smallest film-to-HS2 airflow clearance | 34.445 mm |

The 3D fit results use the placed KiCad models and manufacturer maximum-package envelopes. The current connector, choke and DCON1 measurements were repeated from the FW8 VRML triangle surfaces. The HS2 thermal calculation uses 1 m/s inlet air velocity. Installed diode-to-HS1 interface performance and actual HS2 airflow remain pending physical measurements.
`CAD_verification/Additional_rule_review` enables every optional rule marked ignored in the project. Its ERC produced 127 generic symbol/footprint-name warnings, 22 single-occurrence labels that each join two or three pin nodes, and one explicit four-way connection on BPVM. The expanded DRC returned zero layout violations and zero open connections. Its parity report repeats the same 127 naming hints.

## Manufacturing outputs

The Fabrication_CAM folder contains the native Gerber X2 layers and job, separate plated and unplated Excellon files, two blind-via drill files and the IPC-D-356 netlist. The nominal 1.6 mm ENIG stack uses 70 µm outer and 35 µm inner copper. Five 0.20 mm blind vias connect L1 to L2 and fourteen connect L3 to L4. All 19 drill centres and diameters were compared with KiCad. A future board order requires a supplier quoting these blind spans and copper weights. The finished stackup and manufacturing tolerances should be agreed with that supplier.
