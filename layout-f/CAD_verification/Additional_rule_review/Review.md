# Additional native rules

The project-settings ERC and DRC both report zero violations. This supplemental run enabled every category KiCad listed as ignored in those reports, in a disposable copy with identical copper and schematics. The six rule-severity settings changed only in that copy. The expanded DRC again returned zero layout violations and zero unrouted items. Its schematic parity output lists 127 footprint naming hints. They cover exactly the same 127 references as the expanded ERC. The expanded ERC returned 150 warnings.

| Expanded ERC warning | Count | Review |
|---|---:|---|
| Assigned footprint name falls outside the library symbol's wildcard | 127 | Project-specific footprint names include the reference or layout family. These names differ from the generic library naming hints. `Footprint_name_filters.csv` lists the actual assigned footprints and hints. The physical-to-schematic check independently compares the assigned pads and nets. |
| Global label appears once | 22 | Each label names a connected local network with two or three distinct pin nodes; `Singly_named_nets.csv` lists them all. The copper and native netlist agree. |
| Four-way junction | 1 | On `input_filter.kicad_sch` at (227.33, 186.69) mm, four wires intentionally meet at an explicit junction dot on BPVM. The native netlist records CBD1.2, CBD2.1, CBD3.1, CBD4.1, CBD5.1, UBD1.6. |

The expanded run reported zero SPICE-model-assignment issues. The electrical simulations supplied with this board are separately bound ngspice fixtures. The two optional DRC classes are length-tuning profile geometry and footprint-name filters. KiCad 10.0.7 reports and the detailed lists are in this directory.

For C3 and C7–C10, `../Procurement/Panasonic_output_caps.csv` explicitly compares all three land dimensions against Panasonic’s C10/F12 patterns, verifies both polarities and records the applicable ripple-current rating. Every measured dimension matches the published pattern.
