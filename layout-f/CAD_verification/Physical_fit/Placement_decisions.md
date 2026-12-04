# Layout F placement decisions

`placement_changes.csv` gives the reference, coordinates, angle and face on the original routed F and on FW8. The outline stays at 185.5 × 124.5 mm. J1 stays at its original location and remains accessible from the negative-X edge.

| Parts | Placement and reason |
|---|---|
| LCON1 | The 250 V Würth 74436410150 moves to the underside so its body does not occupy the HS2 inlet. Its third solder land supports the heavy package. The three film capacitors retain their individual damping resistor and return paths. |
| DCON1 | The ES3D moves to the front adjacent to the choke lands. Its cathode is on the J1-positive side. This puts the catch return and connector access on opposite faces. |
| RPRE1 | The 10 Ω resistor moves to the underside and rotates 90°. Its formed leads straddle the front-side QBP2 region; RAW and FEED stay on pads 1 and 2. |
| RF8/CF3, RF9/CF4 | Both primary compensation branches are fitted on the underside by RF5 and return to AGND. The positive CF3 terminal faces RF8. |
| UCL1/UCL2 and RCL1–RCL5, RCL9–RCL12, RCL16, CCL1/CCL2 | The two J2 threshold dividers and comparator are on the secondary underside. RCL16/CCL2 lets the undervoltage reference follow startup without initiating load-return assistance early. |
| QCL1/QCL2 and RCL6–RCL8, RCL13–RCL15 | The LED sink and diversion branches sit near UF2 so their pulsed current stays on the secondary. |
| CP2 | The selected 100 nF C0G part uses 1206 copper at its original centroid. The 90° orientation accommodates its larger pads. |
| CC14 | FW8 changes the soft-start capacitor to a 1.50 µF film body. Its centre, 5 mm lead spacing, hole diameter and pad copper stay at the FW7 coordinates. The placed CC14 and CC7 surfaces on opposite faces are 1.600 mm apart. |

`Connector_production_allowances.csv` compares the new 3D surfaces to the earlier tolerance-reserve calculation. The nominal 3.533 mm LCON1–RPRE1 gap leaves 1.044 mm after the stated allowances. J1 has 1.44 mm of board-thickness clearance and 3.676 mm at the tails after the stated position, metal and package allowances. The nearest film capacitor is 34.445 mm outside the HS2 airflow corridor. The thermal model assumes 1 m/s through HS2. For a later build, support the underside choke through any second-side reflow and mount the through-hole magnetics and heatsinks afterwards. [Würth package and assembly guidance](https://www.we-online.com/components/products/datasheet/74436410150.pdf)
