Section 4.7.1 — choosing the input-filter inductor

Group 15 screened 4.7, 6.8 and 10 µH in series with three 10 µF film capacitors at 60 V input and 5 A output. The excitation comes from the earlier bridge simulations. Figure 4.15 and Table 4.17 use the final, routed Layout F with the fitted dampers.

From this directory, in a Python 3.12 virtual environment:

    python3 -m pip install -r requirements.txt
    python3 vendor_crosscheck.py
    python3 report_rows.py

The second command recomputes 162 rows. The third compares every corner result with reference/vendor_check.csv. At the limiting 196 kHz tone the respective stress-case clearances are 5.16, 8.38 and 11.61 dB. The corresponding hot series paths are 10.38, 14.52 and 22.16 mΩ including the 3 mΩ routing allowance.

emi/results/source_rms_A.csv gives the harmonic RMS current from the sum of the two high-side branches in the earlier ngspice decks at 40, 50 and 60 V. Each clock corner keeps the nominal harmonic amplitudes and shifts their frequencies. The Coilcraft XAL1010 model coefficients in vendor_crosscheck.py use Coilcraft Document 267, pp. 1–2. The stress cases sweep the clock, component tolerances and branch/shared path assumptions at one differential-mode receiver port. The three printed rows use Vin=60, C_each_uF=10, cap_count=3 and mode='stress'. The course Class B average reference and the 150 kHz–30 MHz band are defined in emi/screen.py.

To independently regenerate the archived source harmonics, use ngspice 47 and a local copy of Group 15's original input_filter_candidates.zip:

    python3 rebuild_spectrum.py /path/to/input_filter_candidates.zip --out rebuilt_source_rms_A.csv

The script runs the three original bridge circuits in temporary directories, using their TI TL431 and UCC27211 adaptations, Thomatronik SS2H10 and STMicroelectronics STPS30L30CG/STPS10M120SF models. Each run lasts 550 µs with a maximum step of 1.25 ns. The program computes the spectrum from the final ten 100 kHz bridge periods. Only the optional waveform acquisition step requires these external vendor models.
