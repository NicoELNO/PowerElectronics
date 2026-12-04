# Reproduce Table 6.1

Run these commands from the extracted `table61_pcb_extraction` directory. E is the previous board. F is the final board. All inductances are copper-loop estimates in nH.

## Print the table

    python3 table61.py

Only the Python standard library is needed. The script reads both board outlines directly from the eight straight Edge.Cuts segments and calculates each loop inductance from the supplied signed partial-inductance matrices. It checks each matrix manifest against the SHA-256 of the board file. The DC and redistributed-current results come from different meshes of the same pair of current paths.

    Quantity                            Layout E          Layout F
    Outline (mm)                   141.5 x 124.5     185.5 x 124.5
    DC Q1/Q4 (nH)                          113.5              98.3
    DC Q3/Q2 (nH)                          126.4             118.6
    Redistributed Q1/Q4 (nH)                50.6              43.3
    Redistributed Q3/Q2 (nH)                44.6              42.8

## Rebuild the field calculation

With a Python 3.12 environment:

    python3 -m pip install -r requirements.txt
    python3 rebuild.py

This runs four field solves in sequence, projects their matrices, and prints the table. The polygon files in `geometry/` record the saved filled copper, terminal contact regions and plated vertical connections. The SHA-256 of each native board is carried through the mesh. The 0.28 mm grid uses the DC current distribution. The 0.25 mm grid applies six energy-minimisation iterations to each terminal-pair current. Both use a 0.75 terminal-contact scale. The redistributed result is the published six-iteration estimate. Component package inductance and transformer leakage are outside these PCB figures.

To begin one step earlier and regenerate both polygon files from the native boards, run:

    python3 rebuild.py --kicad-python /path/to/kicad-python

Pass the Python executable from the KiCad 10.0.7 installation with the pcbnew module. The main Python environment still needs the versions listed in requirements.txt. The command reads the board files with their saved zone fills and writes all generated geometry and matrices into `rebuilt/`. It does not refill or save either board. To print those results again:

    python3 table61.py --matrices rebuilt

## Paths and source files

The two bulk-fed conduction paths use the same seven oriented port currents as the original release's `simulator/verification_FW/bridge/bridge_projection.py`:

* Q1/Q4: V1, X1, A1, B4, X4, S4, G1.
* Q3/Q2: V3, X3, B3, A2, X2, S2, G1.

For either path, assign +1 to each listed port and 0 to all others. The loop projection is p-transpose L p, the sum of all 49 signed entries of the selected matrix block. Retaining both off-diagonal entries counts the mutual terms. The original matrix manifests also list C5/C6 values for local capacitor loops; these are different paths.

* `boards/E` and `boards/F`: the two KiCad project/board pairs from the final routed verification release.
* `released/{E,F}/{dc_mesh,edge_mesh}`: original partial-inductance CSV and mesh manifest. E is from the release's `released_E_*` subdirectories and F is from its final `extraction/` directory.
* `solver/E/{native_geometry.py,mesh4.py,ports.py}` and `solver/F/{native_geometry.py,field_mesh.py,ports.py}`: original geometry exporters, field solvers and oriented pin definitions. E uses its original grid origin and F preserves its lattice phase while accommodating the extended board.
* `mesh_table.py`: calls the unmodified solver with all net geometry, solving only the 13 independent terminal excitations needed by the two seven-port paths. Those paths share port G1. The released CSVs contain the entire port set; the new CSVs contain only the selected submatrix.
