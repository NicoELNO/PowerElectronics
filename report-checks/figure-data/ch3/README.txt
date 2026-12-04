Figure 3.12 — Layout F choke current at full load and during overload

With Python 3 and the ReportLab package installed (python3 -m pip install reportlab),
run from the directory in which fw8_plot_data.zip was extracted:

    python3 ch3/plot_choke.py

The result is fw8_audit_choke_peaks.pdf. Use --output PATH for another destination.
The two CSV files are read relative to the script. Neither KiCad nor ngspice is
required to draw the published simulation outputs.

Sources in Group15_Layout_F_Final_Routed_Verification.zip:
  ch3/choke_current_limits.csv copies valley_il and peak_il from
  results/regulation/{40,50,60}/result.csv, and peak_entire_event_A from
  results/transients/overload.csv (matched by input voltage).
  ch3/overload_60V_native_window.csv is the unmodified copy of
  results/transients/overload_60V_native_window.csv.

The load is 5 A in the regulation cases. In each overload case the load steps to
1.20 ohms. The left panel shows the full-load valley and peak plus the largest
current over the separate overload event. The right panel plots every recorded
60 V sample against the first sample where latch_V exceeds 2.5 V. The dashed
8.50 A line is the hot incremental-inductance qualification endpoint in Table 3.14.
