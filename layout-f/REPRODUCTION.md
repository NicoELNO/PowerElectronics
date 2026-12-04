# Reproduce the routed Layout F

Use Python 3.12 and the packages pinned in `requirements.txt`. From the extracted folder, verify the recorded results with one command.

    python reproduce.py

This defaults to `--captured`. It verifies the native project, extracted parameters, source decks and archived results. It independently re-scores the signed loop-injection waveform, the LISN harmonic and all six spectra, and the complete 40 V pre-event measurement windows. The console lists the open 40 V load-return settling check. It writes `captured_summary.json` and the re-scored evidence to a sibling scratch directory. Use `--work` to choose an empty alternative. The captured-data replay requires Python, NumPy, SciPy and Matplotlib.

To regenerate the circuits and launch the independent long simulations, use an ngspice 47 console executable and a C compiler for the firmware replay. On Windows, set `NGSPICE` to `ngspice_con.exe` or supply it with `--ngspice`. Install the recorded packages with `python -m pip install -r requirements.txt`. Keep the release and scratch near the drive root.

    python reproduce.py --full

The full run stages a writable copy, executes each ngspice group sequentially and can take many hours. The 40 V model has a known numerical convergence limit, and the optional full run can stop at that transient. The captured-data path verifies the delivered observations independently of a new solver run. ERC, DRC, the schematic PDF and the exported board views are in `CAD_verification` and `Views`.

`python reproduce.py --groups return-clamp --ngspice /path/to/ngspice` repeats the short secondary-clamp diagnostic against the saved 40 V waveforms. Its 11.392 ms observation and model boundaries are described in `results/return-clamp/README.md`.

For a short installation and portability check, use python reproduce.py --smoke. This repeats the complete 60 V current-corner plug-in waveform and a 400 µs portion of the calibrated 50 V switched case, including 100 µs after its temporary initialization clamp opens. The smoke check measures J1 current, both inductor-voltage polarities, J2, bridge bus and latch. The associated full 64 ms closed-loop case, frozen 37,999.50 Ω RP1 and local TL431 initialization library are in simulator/examples/regulated_50V. The complete reference setting used for the room calibration is in simulator/verification_FW/optical_nonlinearity/RP1_28k7_11n_delayed_UV. The two libraries use the same electrical characteristics and differ in their saved capacitor initial conditions.

Results from a fresh run appear under scratch/qualification; control return ratios are under scratch/programs/verification_FW/compensation/phase_band/FW8_routed; scratch/signed_injection contains the matching 50 V switched check. The complete command runs input, startup, fault, EMI, stability, regulation, transient, loss and commutation checks. python reproduce.py --verify-only performs file integrity checks. python reproduce.py --help lists the individual groups. Run seeds before dependent native cases, startup before delay, power/receiver/regulation before noise and summary, and control before injection.

The supplied Layout E forced-switching sources include each converged original case, its status and device models, plus the two matrix pairs consumed by the prepare step. Earlier on-board values are only used as control or comparison inputs. The revised-board runs use extraction/qualified_params.json; see simulation result scopes for modeling assumptions and the separate installed-assembly thermal estimates.

`python reproduce.py --groups layout-e-endpoints` repeats the original 40, 50 and 60 V Layout E stage over 550 µs, measures connector and source power separately and integrates the change in stored energy over the historical 450–550 µs window. The original cases and archived logs are in `simulator/reference/Layout_E_stage`. Results are written to `qualification/evidence/layout-E-endpoints` in scratch. The full command runs this group before scoring full-load and thermal results.

To regenerate the meshes themselves, use the same release and run the following command from its root. The --kicad-python path must point to a Python with the KiCad 10 pcbnew bindings. Re-extraction regenerates the filled-copper geometry, DC mesh and edge mesh. The bridge and filter calculations already included in the release use these stored matrices.

    python simulator/verification_FW/revised_cases/extract_revision.py --board KiCad/Group15_FullBridge.kicad_pcb --out ../recalculated_extraction --kicad-python "C:/Program Files/KiCad/10.0/bin/python.exe"

For macOS or Linux, substitute the KiCad pcbnew-enabled Python executable. The default verification repeats the original room-temperature RP1 selection independently and verifies its recorded value before continuing to the 40/50/60 V runs.

The board-bound startup population is in simulator/startup_population.json. The runner passes this exact file to the native qualification driver for a cold, charged or post-BUS_READY startup. The KiCad file and extraction fingerprints match Layout FW8. Layout FW7 supplied the immediately preceding geometry. The equivalence record compares all four native copper artworks and all four drill programs. Its earlier results remain identifiable by their original board fingerprint. The primary soft-start capacitor on FW8 is the WIMA MKS2B041501E00JSSD, 1.5 µF ±5%. The calibration, optical compensation and both secondary assist thresholds are shared at their specified values.

The full run repeats the 33 µF effective CP3 upper-corner startup for 3.0 seconds after the canonical startup. To run it independently, use `python reproduce.py --groups seeds startup high-nr`.

`comparison_sources/First_routed_F.zip` is the unchanged historical project archive used for the 33.75 dBµV, +3.89 dB and 15.46 ns baseline. It includes the original simulation sources, results and CAD. `comparison_sources/Layout_E` holds the editable historical E board, rated at 20.58 ns in the original comparison. Open the current project under `KiCad` at the top level.

To repeat the component-stress work independently, run `python reproduce.py --groups seeds power commutation bank-stress`. The bank-stress group recalculates the coupled VOUT/SGND access, replays three full-load capacitor fixtures, five high-line rectifier corners and the three limiting package-slew witnesses. The 21 commutation cases record each complete rising 10–90% transition on both MOSFET terminals and internal die nodes. Repeating commutation reuses a complete case only when the deck, models, solver, observation code, log and waveforms match their recorded SHA-256 fingerprints. The results compare all 35 relevant executable circuits and their observations with the independently archived FW7 warm-power records under `simulator/reference/FW7_warm_power`. Cold starts use the FW8 soft-start population.

To repeat the saved native KiCad checks, use `python check_kicad.py --cli "C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"` or pass the corresponding CLI for your operating system. `--kicad-python` selects a Python with the matching pcbnew module. This makes a separate scratch project, runs ERC, DRC and schematic parity, exports the XML netlist and compares its 706 pin nodes with all 726 physical copper lands. The JSON reports include the project’s active severities and ignored checks.

`python reproduce.py --groups score-injection` checks the saved signed waveforms and netlist fingerprints, then independently computes the measured fast-loop response in scratch without regenerating the long switched waveform. The default complete command regenerates both polarities.

`python reproduce.py --groups score-input-filter` reconstructs the worked 200 kHz coefficient from the 160,000 saved current and one-port voltage samples. It also checks the worst 150 kHz–30 MHz clearance against every stored FFT bin, recalculates the impedance separation from the native impedances, checks each damper's loss against its measured current and writes the note to `rescored_input_filter/input_filter` in scratch. The full command rebuilds those source simulations before generating the note. For separate reruns of the note, select `input-filter-note` after regulation, receiver, noise-corners, impedance, damping and control.

`check_kicad.py --all-advisories` activates the four additional ERC and two additional DRC categories on a temporary project copy. `CAD_verification/Additional_rule_review` contains their individual advisory explanations. Use a new `--out` directory for this optional pass.
