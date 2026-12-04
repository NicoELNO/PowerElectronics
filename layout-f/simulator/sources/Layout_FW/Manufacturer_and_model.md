# WE-HCF 2815 · 74436410150

The complete nine-page manufacturer datasheet, revision 005.000, is included as `WE_74436410150_rev005.pdf`. Page 1 gives the 250 V operating rating, 1.44 mΩ maximum DCR at 20 °C and the three-land pattern. `Vishay_AC05_pulse_curves.pdf`, page 5, contains the separate repetition-dependent curves for the installed precharge resistor.

Würth Elektronik gives 1.5 µH ±15%, 1.31 mΩ typical and 1.44 mΩ maximum at 20 °C, 43.24 MHz typical self-resonance and 250 V operating voltage. The 36 A rating uses a 50 K rise. The 44 A performance rating uses the manufacturer's IEC 62024-2 test board. Check installed temperature separately. The current datasheet is revision 005.000, 15 November 2024. The included archival revision confirms the same mechanical land geometry. The included manufacturer change notice documents the voltage qualification. [Current datasheet, p. 1](https://www.we-online.com/components/products/datasheet/74436410150.pdf) · [Voltage change notice](https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/6356/PCN_IndHCF_IndHCFT_20241115.pdf)

The source STEP by Würth Elektronik eiSos GmbH & Co. KG is included byte-for-byte as Wurth_WE-HCF-2815_original.step. The project uses a geometrically equivalent, rigidly aligned copy. Its transform in STEP Cartesian coordinates is +90° about Z followed by +3.07574 mm in Y. This locates the winding contacts at the centers of the printed lands. Credit and redistribution terms for the original and the aligned STEP are CC BY-SA 4.0 with the electronic-design exception in the original file header. [Original manufacturer library](https://github.com/WurthElektronik/KiCad-Library/blob/master/3dmodels/Inductor_SMD_Wurth.3dshapes/L_Wurth_WE-HCF-2815.step) · [Manufacturer footprint](https://github.com/WurthElektronik/KiCad-Library/blob/master/footprints/Inductor_SMD_Wurth.pretty/L_Wurth_WE-HCF-2815.kicad_mod) · [License](https://creativecommons.org/licenses/by-sa/4.0/)

## Project land and lead registration

Coordinates are millimetres in the footprint's KiCad top view, origin at the core center, positive Y toward the pair of electrical leads. All three native solder faces have z = 0. Package STEP extents are x = −13.650…+13.650, y = −9.345…+16.255 and z = 0…15.100 mm. The manufacturer's maximum core width/depth is 28.0 × 19.4 mm, with 27.0 mm total lead span and 15.4 mm maximum height.

| Drawing terminal | Schematic / board | Copper center x, y | Copper size | STEP contact range x | STEP contact range y |
|---|---|---:|---:|---:|---:|
| 1 | J1_PLUS | −5.075, 14.355 | 5.33 × 5.59 | −7.085…−3.065 | 12.455…16.255 |
| 2, winding start | VIN_RAW | 5.075, 14.355 | 5.33 × 5.59 | 3.065…7.085 | 12.455…16.255 |
| 3 | Mechanical, unnumbered, electrically floating | 0, −7.720 | 6.35 × 5.28 | −1.500…1.500 | −8.495…−5.845 |

Every contact lies on its own copper/mask/paste land. The nearest contact edge to corresponding land edge is 0.655 mm on each power terminal. Pad 3 carries the package support foot. This project uses the KiCad 10 HCF-2815 drawing orientation and the exact 6.35 mm manufacturer support-land width. Its electrical symbol includes the two winding terminals. The project-local land pattern is adapted from the KiCad libraries L_Wuerth_HCF-2815 footprint under CC BY-SA 4.0 with the electronic-design exception. [KiCad source footprint](https://gitlab.com/kicad/libraries/kicad-footprints/-/blob/master/Inductor_SMD.pretty/L_Wuerth_HCF-2815.kicad_mod) · [KiCad library license](https://www.kicad.org/libraries/license/)

The FW schematic contains 254 circuit components. All 640 symbol pin/net assignments match Layout F, including UB2.2 → FILTER_PA, UB2.3 → VIN_RAW, and UG1/UG2 exposed pads 9 → PGND_S. KiCad ERC reports zero messages under the project rules. The 11-page print identifies the part on sheet 11. Full native evidence is in audit/ and verification_FW/schematic_pin_check.csv.
