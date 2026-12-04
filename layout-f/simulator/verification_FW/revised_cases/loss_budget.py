"""Reconcile Group 15 report Table 7.5 with both supplies and the routed FW8 stage."""
from math import isclose


# Power Electronics 1: Final Report, Table 7.5, printed page 144, watts.
# The three removed rows were published to 1 mW; the total comes from the
# full-precision Layout_E_full_load_efficiency.csv used by the endpoint replay.
REPORT_ROWS = {
    40: (1.934, 0.540, 0.295),
    50: (1.889, 0.724, 0.297),
    60: (1.857, 0.975, 0.298),
}
E_BOARD = "be2a5f1cc2c45de0c1f10b4ce95a5a583060db8d5945c1b02184c35a0d61c433"
NOMINAL_J7_V = 13.0
SUPPORT_A = 0.062   # Report §5.5.1: 128 mA minus 40 + 12 mA gates/drivers and 14 mA relay LED.
BYPASS_DRIVE_A = 0.029631


def j7_budget(driver_W, pulldowns_A):
    """Total J7 at 13 V; bridge charge includes the four 680 pF capacitors."""
    return driver_W + NOMINAL_J7_V * (SUPPORT_A + BYPASS_DRIVE_A + pulldowns_A)


def substitute(volts, e_stage, fw_storage, regulated):
    """Return one loss-allocation row using E, detailed FW8 and settled FW8 records.

    The E row is from layout_E_boundary_and_storage.csv; fw_storage is from
    storage_power.csv, and regulated is the original 40 ms warm result.csv.
    """
    if not (int(e_stage["input_V"]) == volts == int(fw_storage["input_V"]) == int(regulated["line_V"])):
        raise ValueError("Loss records come from different line voltages")
    if e_stage["source_board_sha256"] != E_BOARD:
        raise ValueError("Unexpected Layout E board")
    e_j7, e_input, e_fb = REPORT_ROWS[volts]
    e_loss = float(e_stage["inherited_E_system_loss_W"])
    e_native = float(e_stage["partial_native_board_loss_W"])
    e_gate = float(e_stage["simulated_gateJ7_W"])
    e_contact = float(e_stage["old_stage_onboard_input_contact_W"])
    e_native_fb = float(e_stage["old_stage_J2_feedback_draw_W"])
    residual = e_loss - e_native
    retained = residual - (e_j7 - e_gate) - (e_input - e_contact) - (e_fb - e_native_fb)

    gate = float(fw_storage["J7_driver_W"])
    logic = float(fw_storage["logic_output_pulldowns_A"])
    stage = float(fw_storage["corrected_stage_loss_W"])
    stored = float(fw_storage["total_storage_energy_change_W"])
    checked = float(fw_storage["J1_W"]) + gate - float(fw_storage["J2_W"]) - stored
    if not isclose(checked, stage, abs_tol=0.00005):
        raise ValueError("Detailed stage energy balance differs from supplied loss")
    j7 = j7_budget(gate, logic)
    pullup = float(regulated["primary_pullup_a"])
    # Charge drawn from independent Vref5 comes through the real controller.
    # §5.5.1 allocates the controller as one load. Its datasheet does not state
    # separate RF4 current under the ICC test. Keep it as a bounded sensitivity.
    pullup_sensitivity = NOMINAL_J7_V * pullup
    raw = float(fw_storage["raw_rms_V"])
    pa = float(fw_storage["pa_rms_V"])
    # The firmware's eight enabled 1 ms ticks follow 48 run ticks.
    # RB4 + RB5 = 1020 ohms; sequence_test.c includes 8 ohms for QB2.
    proof_duty = 8 / 56
    bleeder = raw**2 / 10000
    proof = proof_duty * pa**2 / 1028
    raw_divider = raw**2 / 147000
    # Extrapolate LTC4359 typical 12 V in-regulation currents to the line
    # under test. Neither value is a temperature-corner guarantee at 60 V.
    # The PCB ties the IN and SOURCE pins to FEED, 45 mV ahead of PA.
    ideal_diode_bias = (pa + 0.045) * 150e-6 + pa * 5e-6
    # INA149 200 kohm common-mode impedance and both reference pins at 2.5 V.
    # This is the J1 source burden; its signal electronics use the J7 allocation.
    common_mode = (raw + pa) / 2
    sense_pins = common_mode * (common_mode - 2.5) / 200000
    input_add = bleeder + proof + raw_divider + ideal_diode_bias + sense_pins
    # The closed-loop PA proof is a calculated cycle average at the measured
    # rail. The short high-resolution switching window holds that load off.
    total_loss = retained + stage + j7 - gate + input_add
    j2 = float(regulated["eng_output_w"])
    long_j1 = float(regulated["eng_connector_w"])
    long_stage_loss = long_j1 + gate - j2
    total_in = j2 + total_loss
    return dict(
        input_V=volts, PCB=fw_storage["PCB"], E_native_measured_loss_W=e_native,
        E_report_total_loss_W=e_loss, E_board_residual_before_substitution_W=residual,
        E_report_J7_W=e_j7, E_native_gate_J7_W=e_gate, E_report_front_end_W=e_input,
        E_native_input_contact_W=e_contact, E_report_secondary_feedback_W=e_fb,
        E_native_secondary_feedback_W=e_native_fb, E_unallocated_retained_residual_W=retained,
        FW_measured_J1_detailed_W=float(fw_storage["J1_W"]), FW_measured_J2_detailed_W=float(fw_storage["J2_W"]),
        FW_measured_J7_gate_driver_W=gate, FW_detailed_energy_storage_rate_W=stored,
        FW_native_corrected_stage_loss_W=stage, FW_J7_logic_pulldowns_A=logic,
        FW_J7_other_support_A=SUPPORT_A, FW_J7_bypass_drive_A=BYPASS_DRIVE_A,
        FW_J7_non_gate_addition_W=j7 - gate, FW_primary_RF4_from_Vref5_A=pullup,
        FW_J7_sensitivity_if_RF4_external_to_allowance_W=pullup_sensitivity,
        FW_raw_rms_V=raw, FW_pa_rms_V=pa, FW_RB3_bleeder_W=bleeder,
        FW_proof_duty_fraction=proof_duty, FW_RB4_RB5_QB2_proof_W=proof,
        FW_RS3_RS4_RAW_divider_W=raw_divider, FW_UB1_bias_estimate_W=ideal_diode_bias,
        FW_UB2_input_common_mode_estimate_W=sense_pins, FW_added_front_end_W=input_add,
        J2_W=j2, estimated_J7_total_W=j7, estimated_J1_total_W=total_in - j7,
        system_input_J1_plus_J7_W=total_in, system_loss_estimate_W=total_loss,
        two_supply_efficiency_estimate_percent=100 * j2 / total_in,
        observed_J1_long_model_W=long_j1,
        detailed_minus_long_stage_loss_W=stage - long_stage_loss,
        estimated_total_minus_long_mixed_ports_W=total_in - (long_j1 + j7),
        alternative_efficiency_pct_if_RF4_external_to_allowance=100 * j2 / (total_in + pullup_sensitivity),
        J7_200mA_headroom_A=0.2 - j7 / NOMINAL_J7_V,
    )
