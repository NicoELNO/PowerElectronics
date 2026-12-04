"""Reproduce the 200 kHz calculation, damping comparison and Middlebrook note from the routed-board measurements."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np


def read(path):
    with path.open(encoding="utf-8-sig",newline="") as src:
        return list(csv.DictReader(src))


def sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src,"sha256").hexdigest()


def num(row,key):
    return float(row[key])


def phasor(z,places=4):
    return f"{z.real:.{places}f} {'+' if z.imag>=0 else '−'} j{abs(z.imag):.{places}f}"


def blackman_harris(size):
    phase=2*np.pi*np.arange(size)/size
    return .35875-.48829*np.cos(phase)+.14128*np.cos(2*phase)-.01168*np.cos(3*phase)


def native_coefficient(window,record):
    with np.load(window,allow_pickle=False) as data:
        if str(data["board_sha256"])!=record["board_SHA256"] or str(data["case_sha256"])!=record["receiver_case_sha256"] or str(data["raw_wave_sha256"])!=record["receiver_raw_sha256"]:
            raise ValueError("The worked waveform, originating receiver trace and measured case do not match")
        current=data["bridge_input_A"];port=data["one_port_V"]
        dt=float(data["sample_interval_s"]);fi=float(data["frequency_Hz"])
    m=len(current)
    if len(port)!=m or m!=160000 or abs(dt*m-0.0002)>1e-12 or fi!=200000:
        raise ValueError("The example needs 40 complete 200 kHz cycles from the final receiver window")
    theta=2*np.pi*np.arange(m)/m
    win=blackman_harris(m)
    ph=np.exp(-1j*theta*round(fi*m*dt))
    ci=win@(current*ph)/sum(win);cv=win@(port*ph)/sum(win)
    np.testing.assert_allclose([ci,cv],[complex(num(record,"C_I_real"),num(record,"C_I_imag")),
                        complex(num(record,"C_V_real"),num(record,"C_V_imag"))],rtol=2e-8,atol=2e-14)
    np.testing.assert_allclose(abs(ci)*np.sqrt(2),num(record,"I_rms_A"),rtol=2e-8)
    np.testing.assert_allclose(abs(cv)*np.sqrt(2)*1e6,num(record,"V_port_rms_uV"),rtol=2e-8)
    return ci,cv


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("evidence","control","simulator","params","historical","out"):
        parser.add_argument("--"+arg,type=Path,required=True)
    parser.add_argument("--regulated",type=Path,help="Also cross-check the 200 kHz current from the separate 40 ms warmed 60 V case")
    parser.add_argument("--early-ac",action="store_true",help="Use the actual detailed-stage AC witness while long-run RMS data are still pending")
    a=parser.parse_args()
    if a.early_ac and a.regulated is not None:
        parser.error("Use --regulated for the full warm-current result, or --early-ac for the preliminary AC comparison.")
    routed=json.loads(a.params.read_bytes())
    board=routed["board_sha256"]
    choke=routed["guard_component"]
    roots=json.loads(a.historical.read_bytes())["pcb_sha256"]
    rx=a.evidence/"receiver";imp=a.evidence/"impedance";damp=a.evidence/"damping"
    if a.early_ac:damp=damp/"short_window_bias"
    sources={
        "extraction/qualified_params.json":a.params,
        "results/receiver/worked_200kHz_60V.csv":rx/"worked_200kHz_60V.csv",
        "results/receiver/worked_window_60V.npz":rx/"worked_window_60V.npz",
        "results/receiver/receiver_summary.csv":rx/"receiver_summary.csv",
        "results/receiver/limiting_configurations.csv":rx/"limiting_configurations.csv",
        "results/receiver/passive_AC_60V/passive_200k.cir":rx/"passive_AC_60V/passive_200k.cir",
        "results/receiver/passive_AC_60V/passive_200k.dat":rx/"passive_AC_60V/passive_200k.dat",
        "results/impedance/three_impedance_limits.csv":imp/"three_impedance_limits.csv",
        "results/impedance/three_impedance_native_validation.csv":imp/"three_impedance_native_validation.csv",
        "results/control/closed_input/closed_input_bounds.csv":a.control/"closed_input/closed_input_bounds.csv",
        "comparison_sources/historical_boards.json":a.historical,
        "simulator/simulation_FW/source/Layout_F_receiver_60.csv":a.simulator/"simulation_FW/source/Layout_F_receiver_60.csv",
        "simulator/simulation_FW/results/spectra/reference_60.csv":a.simulator/"simulation_FW/results/spectra/reference_60.csv",
        "simulator/reference/F_passive_emissions_limits.csv":a.simulator/"reference/F_passive_emissions_limits.csv",
    }
    one,=read(rx/"worked_200kHz_60V.csv");rxs=read(rx/"receiver_summary.csv")
    imped=read(imp/"three_impedance_limits.csv");validation=read(imp/"three_impedance_native_validation.csv")
    closed=read(a.control/"closed_input/closed_input_bounds.csv")
    damping_rel=damp.relative_to(a.evidence).as_posix()
    peaks=read(damp/"resonances.csv");loss=[] if a.early_ac else read(damp/"resistor_losses.csv")
    for key in ["conditions.json","resonances.csv"]+([] if a.early_ac else ["resistor_losses.csv","currents.csv"]):
        sources["results/"+damping_rel+"/"+key]=damp/key
    ab=json.loads((damp/"conditions.json").read_bytes());lines=(40,50,60)
    if (one["board_SHA256"]!=board or not ab["same_decks_except_three_dampers"] or ab["board_sha256"]!=board
        or any(r["board_sha256"]!=board for r in rxs+imped+validation+peaks+loss)
        or any(r.get("assessed_board_sha256",r["board_sha256"])!=board for r in closed)):
        raise ValueError("Inputs include another routed PCB or unmatched damping circuits")
    if ({(int(r["input_V"]),r["case"]) for r in rxs}!={(v,k) for v in lines for k in ("receiver","limiting_receiver")}
        or len(imped)!=9 or len(validation)!=12 or len(closed)!=3 or (not a.early_ac and len(loss)!=3)):
        raise ValueError("All six receiver cases, nine limits, twelve native impedance checks and three load points are required")
    ci,cv=native_coefficient(rx/"worked_window_60V.npz",one);transfer=cv/ci
    current=np.sqrt(2)*abs(ci);uv=1e6*np.sqrt(2)*abs(cv);tone=20*np.log10(uv)
    ac=np.loadtxt(rx/"passive_AC_60V/passive_200k.dat")
    if len(ac)!=9 or ac[0]!=200000:raise ValueError("Missing complete one-port and three-branch AC current injection")
    ac_z=complex(ac[1],ac[2])
    np.testing.assert_allclose(1e6*current*abs(ac_z),num(one,"AC_predicted_port_RMS_uV"),rtol=1e-8)
    branch_rms=current*np.abs(ac[3::2]+1j*ac[4::2])
    np.testing.assert_allclose(.015e6*sum(branch_rms**2),num(one,"RFD_sum_200kHz_LISN_uW"),rtol=1e-8)
    listed=read(a.simulator/"simulation_FW/source/Layout_F_receiver_60.csv")
    ear=read(a.simulator/"simulation_FW/results/spectra/reference_60.csv")
    first200=next(num(r,"one_port_dBuV") for r in listed if num(r,"frequency_Hz")==200000)
    e200=next(num(r,"one_port_dBuV") for r in ear if num(r,"frequency_Hz")==200000)
    firstmin=min(read(a.simulator/"reference/F_passive_emissions_limits.csv"),key=lambda r:num(r,"remaining_dB"))
    np.testing.assert_allclose(e200,num(one,"E_tone_dBuV"),atol=1e-6)
    limit=num(one,"limit_dBuV")
    nominal_60=next(r for r in rxs if r["case"]=="receiver" and int(r["input_V"])==60)
    for r in rxs:
        name=r["case"]+"_"+r["input_V"]+"V_all_bins.csv";sources["results/receiver/"+name]=rx/name
        name_port="worked_window_60V.npz" if r["case"]=="receiver" and r["input_V"]=="60" else r["case"]+"_"+r["input_V"]+"V_port.npz"
        sources["results/receiver/"+name_port]=rx/name_port
        with np.load(rx/name_port,allow_pickle=False) as cap:
            if str(cap["board_sha256"])!=board or str(cap["case_sha256"])!=r["case_sha256"] or str(cap["raw_wave_sha256"])!=r["raw_wave_sha256"]:
                raise ValueError(f"{name_port} differs from its measured receiver case")
            sig=cap["one_port_V"];dt=float(cap["sample_interval_s"])
        win=blackman_harris(len(sig))
        bin_hz=np.fft.rfftfreq(len(sig),d=dt)
        level_rms=np.sqrt(2)*np.abs(np.fft.rfft((sig-np.mean(sig))*win))/np.sum(win)
        selected=(bin_hz>=150000)&(bin_hz<=30e6);hz=bin_hz[selected]
        amplitude=20*np.log10(np.maximum(level_rms[selected],1e-18)*1e6)
        curve=np.where(hz<.5e6,56.-10.*np.log10(hz/.15e6)/np.log10(.5/.15),np.where(hz<=5e6,46.,50.))
        freq,db,gap=np.loadtxt(rx/name,delimiter=",",skiprows=1,unpack=True);ix=np.argmin(gap)
        np.testing.assert_allclose(freq,hz,rtol=6e-9)
        np.testing.assert_allclose(db,amplitude,atol=2e-6)
        np.testing.assert_allclose(gap,curve-amplitude,atol=2e-6)
        if len(freq)!=int(r["evaluated_fft_bins"]):raise ValueError("FFT bin count differs from the native table")
        np.testing.assert_allclose([gap[ix],freq[ix]],[num(r,"all_bin_minimum_margin_dB"),num(r,"all_bin_limiting_frequency_Hz")],rtol=2e-8)
    worst=min(rxs,key=lambda r:num(r,"all_bin_minimum_margin_dB"))
    corners=read(rx/"limiting_configurations.csv")
    if len(corners)!=3 or any(r["board_sha256"]!=board for r in corners):raise ValueError("Wrong filter corner population")
    worst_line=next(r for r in corners if int(r["J1_V"])==int(worst["input_V"]))
    limiting=min(imped,key=lambda r:num(r,"minimum_separation_dB"))
    cworst=min(closed,key=lambda r:num(r,"gap_dB"))
    iz={(int(r["line_V"]),r["condition"]):r for r in imped}
    for r in imped:
        np.testing.assert_allclose(20*np.log10(num(r,"converter_impedance_ohm")/num(r,"filter_output_ohm")),num(r,"minimum_separation_dB"),atol=2e-8)
    for r in loss:
        np.testing.assert_allclose(sum(.015*num(r,f"RFD{j}_Irms_A")**2 for j in (1,2,3))*1e6,num(r,"RFD_total_uW"),rtol=1e-9)
    def peak(mode,lo,hi):
        return max((r for r in peaks if r["case"]==mode and r["test"]=="transfer" and lo<num(r,"frequency_Hz")<hi),key=lambda q:num(q,"bus_dB"))
    def per_mode(lo,hi):
        return " | ".join(f'{num(r,"frequency_Hz")/1000:.3f} kHz, {num(r,"bus_dB"):+.3f} dB' for r in (peak("fitted",lo,hi),peak("shorted",lo,hi)))
    def peak_reduction(lo,hi):
        return num(peak("shorted",lo,hi),"bus_dB")-num(peak("fitted",lo,hi),"bus_dB")
    def fmtgap(r,key="minimum_separation_dB"):
        return f'{num(r,key):.2f} dB at {num(r,"frequency_Hz")/1000:.3f} kHz'
    if loss:
        loss_note="The full-load sum of `0.015 × Iᵣₘₛ²` for the three resistors is "+", ".join(
            f"{num(r,'RFD_total_uW'):.3f} µW at {int(num(r,'line_V'))} V" for r in sorted(loss,key=lambda q:num(q,"line_V")))+". These currents are measured from 39–40 ms before load removal."
    else:
        loss_note="This AC check uses the measured 700–800 µs DC current from the detailed 60 V stage. The complete 39–40 ms branch-current records are pending."
    loss_note+=f" In the separate 60 V LISN fixture, the 200 kHz component alone accounts for {num(one,'RFD_sum_200kHz_LISN_uW'):.3f} µW across the three resistors. [Damping overlay](../{damping_rel}/damped_vs_shorted.png)"
    if loss:loss_note+=" · [Individual losses](../damping/resistor_losses.csv)"
    ins=[f"# Input-filter verification · Layout F",
        "",f"Board `{board}` · 60 V receiver capture {one['native_capture_UTC'][:10]} UTC · Würth 74436410150 inlet choke. All voltages below are simulated.",
        "","## From bridge current to one LISN port","",
        f"At 60 V and 5 A, the sum of the two high-side branch currents has a weighted mean of {num(one,'bridge_mean_A'):.5f} A in the final 200 µs. The differential model has a 100 µH feed choke, 50 nF coupling capacitor and 100 Ω differential termination. With symmetric differential excitation, one terminated 50 Ω port sees half the differential receiver voltage.",
        "","1. Starting at the first sample in that window, compute `C = Σ[w·x·exp(−j2πft)] / Σw` at 200 kHz. The 160,000 samples span 40 cycles. Using the periodic four-term Blackman–Harris window gives "
        f"`Cᵢ = ({phasor(ci,6)}) A`. The peak is `2|Cᵢ| = {2*abs(ci):.5f} A` and the RMS amplitude is `√2|Cᵢ| = {current:.6f} A`.",
        f"2. Apply the same coefficient to the one-port voltage. `Cᵥ = ({phasor(cv*1e6)}) µV` and `Cᵥ/Cᵢ = ({phasor(transfer*1e6)}) µΩ`. The magnitude is {abs(transfer)*1e6:.4f} µΩ.",
        f"3. The port receives `{current:.6f} A × {abs(transfer)*1e6:.4f} µΩ = {uv:.4f} µV RMS`, or **{tone:.3f} dBµV** relative to 1 µV. An independent AC bridge-current injection gives {num(one,'AC_predicted_port_RMS_uV'):.4f} µV and {num(one,'AC_predicted_dBuV'):.3f} dBµV.",
        "",f"The detailed receiver window ends at 0.800 ms. Mean J2 in that case is {num(nominal_60,'J2_mean_V'):.4f} V, and splitting the 40 cycles into halves changes the 200 kHz tone by {abs(num(nominal_60,'first_last_half_tone_dB_difference')):.3f} dB. The separate regulation run uses a 40 ms loaded interval.",
        "",f"The group's Class B average reference falls from 56 to 46 dBµV on a logarithmic frequency scale between 150 and 500 kHz, stays at 46 dBµV through 5 MHz, then rises to 50 dBµV through 30 MHz. At 200 kHz its limit is {limit:.3f} dBµV, or {10**(limit/20):.2f} µV RMS. The measured bridge harmonic therefore permits up to {10**(limit/20)/current:.2f} µΩ of port transimpedance. Layout E produced {e200:.3f} dBµV, so the required attenuation relative to E was {e200-limit:.3f} dB. The routed revision achieved **{e200-tone:.3f} dB**, leaving **{limit-tone:.3f} dB** at that frequency. First routed F produced {first200:.3f} dBµV.",
        "","| J1, 5 A load | Nominal 200 kHz tone | Smallest full-band FFT margin | Limiting frequency |",
        "|---:|---:|---:|---:|"]
    for v in lines:
        values=[r for r in rxs if int(r["input_V"])==v];nom=next(r for r in values if r["case"]=="receiver")
        wc=min(values,key=lambda r:num(r,"all_bin_minimum_margin_dB"))
        ins.append(f"| {v} V | {num(nom,'tone_dBuV'):.3f} dBµV | {num(wc,'all_bin_minimum_margin_dB'):.3f} dB | {num(wc,'all_bin_limiting_frequency_Hz')/1e6:.3f} MHz |")
    esrs=" / ".join(f"{num(worst_line,f'film{i}_total_ESR_damper_copper_mOhm'):.2f}" for i in (1,2,3))
    esls=" / ".join(f"{num(worst_line,f'film{i}_coupled_diagonal_nH'):.2f}" for i in (1,2,3))
    total_bins=sum(int(r["evaluated_fft_bins"]) for r in rxs)
    ins+=["",f"The smallest sampled margin is **{num(worst,'all_bin_minimum_margin_dB'):.3f} dB at {num(worst,'all_bin_limiting_frequency_Hz')/1e6:.3f} MHz**, at {worst['input_V']} V and {num(worst,'clock_Hz')/1000:.0f} kHz clock. The first routed board recorded {num(firstmin,'remaining_dB'):.3f} dB at {num(firstmin,'at_Hz')/1e6:.3f} MHz. At each input the switched model ran twice, at nominal and at the limiting passive-sweep corner. The six records contain {total_bins:,} in-band FFT bins, including those between switching harmonics. Each sampled window spans 40 clock cycles. This is a differential-mode simulation against the report reference. Common-mode emissions and the hardware receiver bandwidth and detector require a separate measurement.",
          "",f"LCON1 is {choke['L_nominal_uH']:g} µH ±{choke['L_tolerance_pct']:g}% with {choke['SRF_typ_MHz']:g} MHz typical self-resonance. The limiting switched replay used {num(worst_line,'LCON_uH'):.3f} µH, {num(worst_line,'LCON_winding_hot_mOhm'):.3f} mΩ winding resistance at 125 °C, {num(worst_line,'LCON_stray_pF'):.3f} pF across the winding and {num(worst_line,'common_film_return_nH'):.2f} nH common film-return inductance. Including each damper and its copper, the film branches were {esrs} mΩ with {esls} nH on the inductance-matrix diagonal. The frequency-domain search predicted {num(worst_line,'passive_search_margin_dB'):.3f} dB at this corner. [Actual limiting component values](../receiver/limiting_configurations.csv)",
          "","[Current and port waveform](../receiver/worked_200kHz_60V.png) · [Three-board LISN overlay](../receiver/three_boards_LISN.png) · [Complete worked waveform](../receiver/worked_window_60V.npz)",
          "","## Fitted and shorted damping resistors","",
          f"Each 10 µF film capacitor has its own 15 mΩ resistor. The 60 V AC comparison holds the source lead, extracted return and mutual inductance, capacitor ESR and ESL, and {ab['source_current_A']:.4f} A DC bridge draw fixed. Only RFD1–RFD3 change. The gain is measured from the source to the bridge bus.",
          "","| Local transfer peak | Three 15 mΩ resistors | Three shorts |","|---|---:|---:|",
          f"| Main filter mode | {per_mode(1000,12000)} |",f"| Film-bank mode | {per_mode(15000,35000)} |","",
          f"The resistors reduce the main peak by {peak_reduction(1000,12000):.4f} dB and the film-bank peak by {peak_reduction(15000,35000):.3f} dB. "+loss_note,
          "","## Middlebrook impedance separation","",
          "The injection port is bridge VIN relative to primary AGND. For `|Z_o|`, zero the upstream AC voltage, retain the lead and input filter, then inject 1 A into the bus. For the converter impedances, perturb the same port by 1 V and define positive current into the converter. For `|Z_N|`, adjust the command until the incremental J2 voltage is zero. For `|Z_D|`, hold the incremental peak-current command at zero with the inner current-mode dynamics active. Holding duty at zero perturbation gives the separate fixed-duty result. Each model retains its operating load.",
          "","| J1 | Output nulled | Peak-current command held | Duty held | Both feedback loops closed |","|---:|---:|---:|---:|---:|"]
    for v in lines:
        live=next(r for r in closed if int(r["input_V"])==v)
        ins.append("| "+f"{v} V | "+" | ".join([fmtgap(iz[v,kind]) for kind in ("output nulled","current-command held","duty held")]+[fmtgap(live,"gap_dB")])+" |")
    ins+=["",f"Each entry is the minimum `20 log₁₀(|Zconverter|/|Zₒ|)` across the tested plant and filter corners from 10 Hz to one tenth of the oscillator frequency. The closest case is {limiting['line_V']} V, {num(limiting,'load_A'):g} A, {num(limiting,'oscillator_Hz')/1000:.0f} kHz, {limiting['condition']}. At {num(limiting,'frequency_Hz')/1000:.3f} kHz the converter is {num(limiting,'converter_impedance_ohm'):.3f} Ω and the filter is {num(limiting,'filter_output_ohm'):.3f} Ω. With both actual feedback loops closed, the smallest ratio is {num(cworst,'Zin_closed_ohm'):.3f} Ω / {num(cworst,'Zo_ohm'):.3f} Ω, or **{num(cworst,'gap_dB'):.3f} dB**. The 12 native AC rechecks left at most {max(num(r,'max_nulled_output_V_per_V') for r in validation):.2e} V/V at the nulled output.",
          "","The native AC plots mark the closest sampled frequency. The table refines the open-loop minima between samples.",
          "","[Current-command plot](../impedance/FW_three_impedances_command.png) · [Fixed-duty plot](../impedance/FW_three_impedances_duty.png) · [Closed-loop input impedance](../control/closed_input/closed_input_impedance.png)",
          "",f"Comparison sources are Layout E `{roots['Layout_E'][:12]}` and first routed F `{roots['first_routed_F'][:12]}`. The [data index](Evidence.csv) identifies the measured decks, CSVs and waveform fingerprints."]
    if any(r.get("measured_source_board_sha256",board)!=board for r in closed):
        equivalence=a.control/"warm_equivalence/warm_control_equivalence.json"
        equiv=json.loads(equivalence.read_bytes())
        if equiv["applicable_routed_board_sha256"]!=board or any(r["measured_source_board_sha256"]!=equiv["source_board_sha256"] for r in closed):
            raise ValueError("The prior measured closed-loop circuit lacks a matching board equivalence record")
        sources["results/control/warm_equivalence/warm_control_equivalence.json"]=equivalence
        position=next(i for i,s in enumerate(ins) if s.startswith("The native AC plots"))
        ins[position]+=" The closed-loop input-impedance measurements come from FW7. The [warm-circuit equivalence record](../control/warm_equivalence/warm_control_equivalence.json) ties them to FW8 through the unchanged settled control circuit and extracted copper. The other three impedance checks used the FW8 input network."
    if a.regulated is not None:
        from read_regulation_window import read_regulation_window
        current_sources={int(q["line_V"]):q for q in read(damp/"currents.csv")}
        origins={}
        for r in loss:
            line=int(r["line_V"])
            record=current_sources[line]
            prefix=record.get("source_kind")=="retained original pre-event"
            case=a.evidence/"regulated-40-pre-event/source" if prefix else a.regulated/str(line)
            report=case/("case.log" if prefix else "result.csv")
            measured,origins[line]=read_regulation_window(case,board,case if prefix else None)
            if (record["board_sha256"]!=board or record["source_case_sha256"]!=sha(case/"case.cir")
                or record["source_result_sha256"]!=sha(report) or record["measurement_method"]!=origins[line]):
                raise ValueError(f"{line} V damper currents do not match the recorded native circuit")
            np.testing.assert_allclose([num(r,f"RFD{i}_Irms_A") for i in (1,2,3)],[num(measured,f"ifilm{i}_rms") for i in (1,2,3)],rtol=1e-10)
            if prefix:
                for name in ("source_receipt.json","case.cir","case.log","reference.lib","conditions.json",".spiceinit","spice.rc"):
                    sources["results/regulated-40-pre-event/source/"+name]=case/name
                position=next(i for i,s in enumerate(ins) if s.startswith("The resistors reduce"))
                ins[position]+=" At 40 V the full 39–40 ms measurement precedes the logged 51.059 ms numerical stop during load return. The load-return assessment uses a separate record."
            else:
                sources[f"results/regulation/{line}/result.csv"]=report
            if origins[line]=="equivalent":
                sources[f"results/regulation/{line}/electrical_equivalence.json"]=case/"electrical_equivalence.json"
        steady=a.regulated/"60"
        path=steady/"bridge_current_adaptive.csv"
        time,amps=np.loadtxt(path,delimiter=",",skiprows=1,unpack=True)
        grid=.0398+np.arange(160000)*.0002/160000
        if time[0]>grid[0] or time[-1]<grid[-1]:raise ValueError("The warmed bridge-current sample is incomplete")
        window=blackman_harris(len(grid));phase=2*np.pi*np.arange(len(grid))*40/len(grid)
        ir=abs(window@(np.interp(grid,time,amps)*np.exp(-1j*phase))/np.sum(window))*np.sqrt(2)
        est=20*np.log10(abs(transfer)*ir*1e6)
        if not one.get("separate_40ms_model_Irms_A"):
            raise ValueError("Re-score the receiver with --regulated before generating the final note.")
        np.testing.assert_allclose([ir,est],[num(one,"separate_40ms_model_Irms_A"),num(one,"separate_I_through_rx_Z_dBuV")],rtol=2e-8)
        note=f"The independent 39.8–40.0 ms bridge-current record gives {ir:.6f} A RMS at 200 kHz. Applying the same port transfer gives {est:.3f} dBµV as a source-waveform cross-check."
        if origins[60]=="equivalent":
            note+=" This warmed waveform comes from the earlier electrically equivalent deck. The board and deck fingerprints are in the data index."
        position=next(i for i,s in enumerate(ins) if s.startswith("The detailed receiver window"))
        ins[position]+=" "+note
        sources["results/regulation/60/bridge_current_adaptive.csv"]=path
    a.out.mkdir(exist_ok=True,parents=True)
    (a.out/"Worked_harmonic_and_input_impedance.md").write_text("\n".join(ins)+"\n",encoding="utf-8")
    with (a.out/"Evidence.csv").open("w",encoding="utf-8",newline="") as file:
        w=csv.writer(file);w.writerow(("release_relative_file","sha256","bytes"))
        for label,src in sources.items():w.writerow((label,sha(src),src.stat().st_size))
    print("Routed",board,"200 kHz",tone,"dBuV; minimum FFT clearance",worst["all_bin_minimum_margin_dB"],"dB")


if __name__=="__main__":
    main()
