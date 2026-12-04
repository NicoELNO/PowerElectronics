"""Room-temperature, 50 V/5 A precision-divider selection for Layout FW."""
import json
import re
from pathlib import Path

RP1_ROOM_OHM=37999.20
RF1_ROOM_OHM=38000.

def bind(deck, preserve_tolerance):
    def upper(match):
        resistance=RP1_ROOM_OHM
        if preserve_tolerance:
            resistance*=float(match[2])/38000.
        return match[1]+f"{resistance:.12g}"
    deck=re.sub(r"^(Racc_top\s+\S+\s+\S+\s+)([0-9.]+)",upper,deck,flags=re.M|re.I)
    if not preserve_tolerance:
        deck=re.sub(r"^(Rf1\s+\S+\s+\S+\s+)\S+",lambda m:m[1]+"38000",deck,flags=re.M|re.I)
    return deck

def report(out,geometry):
    from summarize import rows
    predicted_servo=4.178931
    vref=2.500
    gain=.1*1e6
    rp2=10000.
    result=dict(board_sha256=geometry["board_sha256"],line_V=50,design_load_A=5,temperature_C=27,
                reference_V=vref,RP2_ohm=rp2,RF1_fixed_ohm=RF1_ROOM_OHM,
                estimated_50V_servo_V=predicted_servo,opamp_DC_gain=gain,
                calculated_RP1_ohm=rp2*(12/(vref+predicted_servo/gain)-1),
                selected_RP1_ohm=RP1_ROOM_OHM,
                selection_equation="RP2*(12/(2.500 + Vservo/(gm*Rpole)) - 1); gm=0.1 S, Rpole=1 MOhm.",
                initial_operating_point_source="50 V nominal full-load fixture Cacc_pole operating-point voltage",
                hardware="Select physical RP1 once at 50 V, 5 A and room temperature; repeat line tests without retrimming.")
    if (out/"regulated.csv").exists():
        complete=rows(out/"regulated.csv")
        result["independent_switched_check"]=[dict(line_V=r["line_V"],mean_J2_V=r["mean_j2"],
            J2_minus_12_mV=(r["mean_j2"]-12)*1000,mean_servo_V=r.get("fw_servo_mean"),
            mean_accp_V=r.get("fw_accp_mean"),steady_interval_ms=[39,40]) for r in complete]
    (out/"calibration.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
