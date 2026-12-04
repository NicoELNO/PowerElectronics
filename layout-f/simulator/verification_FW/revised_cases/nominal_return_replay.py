"""Replay a numerically truncated return from the same measured operating point and compare its overlap."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys

import numpy as np
from scipy.optimize import brentq

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"optical_nonlinearity"))
from device_model import anchors,load_curves,sample
from settled_pilot import set_dc_initial_conditions,simulate,solve_feedback
from regulated_and_return import OPEN,RESTORE,sha
from matched_load import ic
sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from run import csvout,measures
sys.path.insert(0,str(HERE.parent/"disturbances"))
from analyze import settling


def write_event(path,wave):
    np.savetxt(path,wave,delimiter=",",fmt="%.12g",
               header="time_s,J2_V,latch_V,Vcommand_V,choke_A,bus_V,servo_V",comments="")


def publish(src,d,cfg,native,replay,original,result):
    if d.parent!=src or d.name!="return_replay":raise ValueError("Publish the return under its original case")
    destination=src/"result.csv"
    if destination.exists():
        with destination.open() as f:
            import csv
            prior=next(csv.DictReader(f))
        if prior.get("return_evidence_method") not in ("matched_native_replay","reconstructed_state_replay","observed_return_only"):
            raise ValueError("A different completed native result already exists")
    timing=json.loads((d/"conditions.json").read_text())
    offset=timing["shifted_seconds"];last=original["end_time"];m=result["metrics"]
    # Both component exports use the original clock epoch and retain endpoints.
    def compact(wave):
        indexes=np.unique(np.r_[np.arange(0,len(wave),8),len(wave)-1])
        return wave[indexes]
    primary=compact(native[native[:,0]>=OPEN-.0004])
    secondary=replay.copy();secondary[:,0]+=offset;secondary=compact(secondary[secondary[:,0]>=OPEN-.0004])
    combined=np.vstack((primary,secondary[secondary[:,0]>last]))
    if np.any(np.diff(combined[:,0])<=0) or not last-1e-7<primary[-1,0]<=last:
        raise ValueError("Invalid measured waveform seam")
    write_event(src/"primary_observed_event.csv",primary);write_event(d/"replay_event.csv",secondary)
    write_event(src/"event_trace.csv",combined)
    bridge=np.loadtxt(src/"bridge_current_adaptive.dat")
    if bridge[0,0]>=.0398 or bridge[-1,0]<=.04:raise ValueError("Invalid independent FFT capture")
    np.savetxt(src/"bridge_current_adaptive.csv",bridge,delimiter=",",fmt="%.12g",header="time_s,bridge_input_A",comments="")
    original_peak=original["open_j2_max"];rise=(original_peak-original["before"])*1000
    mode=result.get("publication_scope",result.get("initialization_mode","matched_native_replay"))
    srcrow=dict(**original,line_V=cfg["line_V"],case_sha256=cfg["case_sha256"],reference_lib_sha256=cfg["reference_lib_sha256"],
                rise_mV=rise,absolute_peak_V=original_peak,full_event_peak_V=max(original_peak,original["return_j2_max"],m["return_j2_max"]),
                recovered_ms=result["native_recovery_ms"],minimum_dwell_us=100.0,
                drift_mV=1000*(original["precondition_end"]-original["precondition_start"]),
                rise_pass=rise<=360,absolute_pass=original_peak<=12.36,
                latch_clear=max(original["settled_latch_max"],original["open_latch_max"],original["return_latch_max"],m["return_latch_max"])<2.5,
                return_evidence_method=mode,primary_end_s=last,return_replay_actual_end_s=m["end_time"],
                qualified_event_end_s=m["end_time"]+offset,restored_observation_ms=result["restored_observation_ms"],
                replay_return_min_V=m["return_j2_min"],replay_return_max_V=m["return_j2_max"],replay_return_latch_max_V=m["return_latch_max"],
                observed_return_latch_max_V=max(original["return_latch_max"],m["return_latch_max"]),
                observed_event_end_s=m["end_time"]+offset,
                qualification_receipt="return_replay_receipt.json")
    if mode=="observed_return_only":
        srcrow["settling_status"]="Sustained return to 11.88 to 12.12 V remains unconfirmed at the observed endpoint."
    names=("case.cir","reference.lib","spice.rc",".spiceinit","conditions.json","case.log",
           "primary_observed_event.csv","event_trace.csv","bridge_current_adaptive.csv",
           "return_replay/case.cir","return_replay/reference.lib","return_replay/spice.rc","return_replay/.spiceinit",
           "return_replay/case.log","return_replay/conditions.json","return_replay/overlap_result.json",
           "return_replay/overlap_cycle_means.csv","return_replay/replay_event.csv")
    if mode in ("reconstructed_state_replay","observed_return_only"):
        names+=("return_replay/reconstruction/controller_state.json","return_replay/reconstruction/passive_states.json")
    receipt=dict(method=mode,board_sha256=cfg["board_sha256"],input_V=cfg["line_V"],
                 primary_actual_end_s=last,primary_trace_end_s=primary[-1,0],primary_planned_end_s=cfg["end_s"],
                 replay_actual_end_s=m["end_time"],original_epoch_offset_s=offset,
                 qualified_event_end_s=m["end_time"]+offset,restored_observation_ms=result["restored_observation_ms"],
                 regulation_and_power="First native run only; 39–40 ms and 39.9–40 ms windows.",
                 release_peak_and_return_minimum="First native run, both extrema preceding the solver interruption.",
                 settling_time=("Sustained settling time unconfirmed. Recent excursions and the solver stop preclude a lasting-recovery claim."
                                if mode=="observed_return_only" else "Independent validated native replay."),
                 plot_join="Primary data through its actual stop; only subsequent replay samples are appended.",
                 maximum_observed_return_latch_V=srcrow["observed_return_latch_max_V"],
                 overlap=result["overlap"],
                 files_sha256={s:sha(src/s) for s in names})
    # Publish result.csv last so independent scorers cannot see a half-built pair.
    pending=src/"result.pending.csv";csvout(pending,[srcrow]);receipt["result_csv_sha256"]=sha(pending)
    (src/"return_replay_receipt.json").write_text(json.dumps(receipt,indent=2))
    pending.replace(destination)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("case","out","ngspice"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--after-ms",type=float,default=13)
    p.add_argument("--score-only",action="store_true")
    p.add_argument("--publish",action="store_true",help="Publish the qualified event and original 40 ms readings once overlap is validated")
    a=p.parse_args();src=a.case.resolve();d=a.out.resolve();d.mkdir(parents=True,exist_ok=True)
    exe=a.ngspice.resolve()
    cfg=json.loads((src/"conditions.json").read_text())
    deck=(src/"case.cir").read_text(encoding="latin1");log=(src/"case.log").read_text(encoding="latin1")
    if cfg["case_sha256"]!=sha(src/"case.cir") or cfg["reference_lib_sha256"]!=sha(src/"reference.lib"):
        raise ValueError("Original native model identity changed")
    met=measures(log);last=met["end_time"]
    if not (re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",log,re.I) and RESTORE+.001<last<cfg["end_s"]):
        raise ValueError("Expected a complete regulated sample and removal followed by a truncated return")
    native=np.loadtxt(src/"event_uniform.dat")
    native=native[native[:,0]<=last]  # ngspice linearize pads to requested stop time after a solver abort.
    pre=(native[:,0]>=.039)&(native[:,0]<=.04)
    target=float(native[pre,3].mean());measured_servo=float(native[pre,6].mean())
    start=.00200125;restore=start+.004;stop=restore+a.after_ms/1000;offset=OPEN-start
    names=("J2","latch","Vcommand","choke","bus","servo")
    if not a.score_only:
        for n in ("reference.lib","spice.rc",".spiceinit"):shutil.copyfile(src/n,d/n)
        parts=cfg["selected_parts"];dev=sample(load_curves(),.9,anchors()[.9],25)
        op=solve_feedback(deck,d,exe,target);op["servo_V"]=measured_servo
        op["J2_DC_V"]=met["mean_j2"]
        replay=set_dc_initial_conditions(deck,dev,op,parts)
        source_A=-met["isource"];bus=met["mean_bus"]
        if source_A<=0:raise ValueError("Unexpected source-current orientation")
        winding_R=float(re.search(r"^Rchoke \S+ \S+ (\S+)",replay,re.M)[1])
        for ref,val in (("Lsource",source_A),("Lchoke",source_A),("Cinput",bus),("Cc5",bus),("Cc6",bus),
                        ("Cchoke",source_A*winding_R),("Lmag",met["eng_imag_min"])):
            replay=ic(replay,ref,val)
        for k in range(3):replay=ic(replay,"Cfilm"+str(k),bus+source_A*winding_R)
        measured_choke=float(np.interp(offset,native[:,0],native[:,4]))
        beta=float(re.search(r"^Bchoke .*?I=V\(phi\)\+([\d.eE+-]+)\*V\(phi\)\^3",replay,re.M|re.I)[1])
        replay=ic(replay,"Cflux",brentq(lambda x:x+beta*x**3-measured_choke,0,10))
        old="Bload out s0 I=(time>0.04000125 && time<0.04400125 ? 1e-9*V(out,s0):5)"
        if replay.count(old)!=1:raise ValueError("Unexpected load schedule")
        replay=replay.replace(old,f"Bload out s0 I=(time>{start:.9g} && time<{restore:.9g} ? 1e-9*V(out,s0):5)")
        replay=replay[:replay.index("\n.tran ")]
        signals="v(out) v(mem) v(vcommand) i(vprobe) v(bus) v(servo)"
        # A first-order implicit integrator remains stable as the bridge enters pulse skipping.
        replay+=f"\n.option klu method=gear maxord=1 itl4=300\n.tran 55n {stop:.12g} .0013 15n uic\n.save {signals} v(guarded)\n.control\nset numdgt=12\nrun\n"
        replay+="let end_time=time[length(time)-1]\nprint end_time\n"
        for k,optype,channel,lo,hi in (
            ("before","avg","v(out)",start-.00003,start),("open_j2_max","max","v(out)",start,restore),
            ("return_j2_min","min","v(out)",restore,stop),("return_j2_max","max","v(out)",restore,stop),
            ("open_latch_max","max","v(mem)",start,restore),("return_latch_max","max","v(mem)",restore,stop),
            ("return_choke_peak","max","i(vprobe)",restore,stop),("return_guard_max","max","v(guarded)",restore,stop),
            ("return_cmd_min","min","v(vcommand)",restore,stop),("return_cmd_max","max","v(vcommand)",restore,stop)):
            replay+=f"meas tran {k} {optype} {channel} from={lo:.12g} to={hi:.12g}\n"
        replay+=f"linearize {signals}\nset wr_singlescale\nwrdata replay_uniform.dat {signals}\nquit\n.endc\n.end\n"
        (d/"case.cir").write_text(replay,encoding="latin1")
        (d/"conditions.json").write_text(json.dumps(dict(board_sha256=cfg["board_sha256"],line_V=cfg["line_V"],
            parent_case_sha256=cfg["case_sha256"],parent_reference_sha256=cfg["reference_lib_sha256"],
            parent_log_sha256=sha(src/"case.log"),parent_true_end_s=last,measured_preceding_native_wave_sha256=sha(src/"event_uniform.dat"),
            case_sha256=sha(d/"case.cir"),reference_lib_sha256=sha(d/"reference.lib"),
            shifted_seconds=offset,precondition_s=start,restoration_s=restore,end_s=stop,initial_feedback=op,
            recorded_choke_at_initial_clock_phase_A=measured_choke,mean_source_A=source_A,mean_bus_V=bus),indent=2))
        print("Starting switched overlap replay",cfg["line_V"],start,restore,stop,flush=True)
        sim=simulate(exe,d,"case")
        if "Using KLU as Direct Linear Solver" not in sim:raise ValueError("KLU was not selected")
    m=measures((d/"case.log").read_text(encoding="latin1"))
    if m["end_time"]<stop-1e-9:raise ValueError("Truncated replay")
    replay=np.loadtxt(d/"replay_uniform.dat");replay=replay[replay[:,0]<=m["end_time"]+1e-10]
    recovery=settling(replay[:,0],replay[:,1],restore)
    if recovery is None or recovery=="":raise ValueError("Replay did not establish recovery in its observed window")
    axis=replay[:,0]+offset
    # Compare complete-cycle means to avoid carrier-edge interpolation artefacts.
    edges=np.arange(OPEN-.0005,last-10e-6,10e-6)
    rows=[];difference={}
    for k,name in enumerate(names,1):
        ta=native[:,0];lo=np.searchsorted(ta,edges);hi=np.searchsorted(ta,edges+10e-6)
        ln=np.searchsorted(axis,edges);hn=np.searchsorted(axis,edges+10e-6)
        ref=np.array([native[i:j,k].mean() for i,j in zip(lo,hi)])
        tst=np.array([replay[i:j,k].mean() for i,j in zip(ln,hn)])
        difference[name]=dict(rms=float(np.sqrt(np.mean((ref-tst)**2))),max_abs=float(np.max(np.abs(ref-tst))))
        if not rows:rows=[dict(time_from_release_ms=1000*(t-OPEN)) for t in edges]
        for row,v1,v2 in zip(rows,ref,tst):row.update({name+"_original":v1,name+"_replay":v2})
    csvout(d/"overlap_cycle_means.csv",rows)
    first_peak=met["open_j2_max"];first_min=met["return_j2_min"];full_peak=m["open_j2_max"];full_min=m["return_j2_min"]
    quality=dict(initial_J2_difference_V=m["before"]-met["before"],release_peak_difference_V=full_peak-first_peak,
                 return_min_difference_V=full_min-first_min,overlap_duration_after_restoration_ms=1000*(last-RESTORE),
                 complete_cycle_means=difference,latch_clear=m["return_latch_max"]<2.5 and met["return_latch_max"]<2.5)
    accepted=(abs(quality["initial_J2_difference_V"])<=.005 and abs(full_peak-first_peak)<=.015 and
              abs(full_min-first_min)<=.015 and difference["J2"]["rms"]<=.010 and difference["J2"]["max_abs"]<=.030 and
              difference["choke"]["rms"]<=.15 and difference["servo"]["rms"]<=.025 and
              difference["Vcommand"]["rms"]<=.050 and difference["bus"]["rms"]<=.10 and quality["latch_clear"])
    result=dict(board_sha256=cfg["board_sha256"],replay_case_sha256=sha(d/"case.cir"),native_recovery_ms=recovery,
                restored_observation_ms=a.after_ms,overlap_accepted=bool(accepted),overlap=quality,metrics=m)
    (d/"overlap_result.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2),flush=True)
    if not accepted:raise ValueError("Independent return deviated beyond the overlap acceptance bands")
    if a.publish:publish(src,d,cfg,native,replay,met,result)


if __name__=="__main__":main()
