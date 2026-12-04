"""Reconstruct the native 49 ms state and finish only the unobserved part of the 40 V return."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np

from nominal_return_replay import OPEN,RESTORE,csvout,measures,publish,settling,sha,simulate


def install_state(deck,ref,value):
    p=r"^("+re.escape(ref)+r"\s+\S+\s+\S+\s+\S+)(?:\s*\bIC=\S+)?[ \t]*$"
    deck,n=re.subn(p,lambda m:f"{m[1]} IC={value:.15g}",deck,flags=re.I|re.M)
    if n!=1:raise ValueError(f"Unmatched energy storage element {ref}")
    return deck


def winding_retry(directory,exe):
    if not re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",(directory/"case.log").read_text(encoding="latin1"),re.I):
        raise ValueError("A winding retry requires a recorded native timestep failure")
    receipt=json.loads((directory/"conditions.json").read_text())
    if (not receipt.get("numeric_retry") or receipt["case_sha256"]!=sha(directory/"case.cir")
            or receipt["reference_lib_sha256"]!=sha(directory/"reference.lib")):raise ValueError("Wrong LED retry input")
    from norton_windings import norton_windings
    history=directory/"numerical_history"/"late_explicit_led_probe";history.mkdir(parents=True,exist_ok=True)
    for name in ("case.cir","case.log","conditions.json","reference.lib",".spiceinit","spice.rc","replay_uniform.dat"):
        if (directory/name).is_file():shutil.copyfile(directory/name,history/name)
    equivalent,windings=norton_windings((directory/"case.cir").read_text(encoding="latin1"))
    (directory/"case.cir").write_text(equivalent,encoding="latin1")
    receipt["prior_LED_replay_sha256"]=receipt["case_sha256"];receipt["case_sha256"]=sha(directory/"case.cir")
    receipt["equivalent_winding_ports"]=windings
    (directory/"conditions.json").write_text(json.dumps(receipt,indent=2))
    simulate(exe,directory,"case")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("case","out","ngspice"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--passives",type=Path);p.add_argument("--control",type=Path)
    p.add_argument("--after-ms",type=float,default=13);p.add_argument("--score-only",action="store_true")
    p.add_argument("--continue-winding-retry",action="store_true",help="Resume after an archived, already completed numerical failure")
    p.add_argument("--allow-partial",action="store_true",help="Save an interrupted overlap diagnostic without publishing recovery")
    p.add_argument("--observed-scope",action="store_true",help="Publish the genuine overlap-qualified interval with open settling and run no further retries")
    p.add_argument("--publish",action="store_true");a=p.parse_args()
    src=a.case.resolve();d=a.out.resolve();d.mkdir(parents=True,exist_ok=True)
    cfg=json.loads((src/"conditions.json").read_text());first=measures((src/"case.log").read_text(encoding="latin1"));last=first["end_time"]
    native=np.loadtxt(src/"event_uniform.dat");native=native[native[:,0]<=last]
    original=(src/"case.cir").read_text(encoding="latin1")
    if not (cfg["case_sha256"]==sha(src/"case.cir") and cfg["reference_lib_sha256"]==sha(src/"reference.lib")
            and RESTORE+.001<last<cfg["end_s"]):
        raise ValueError("Wrong or incomplete source of initialization")
    start=.049;finish=RESTORE+a.after_ms*.001;stop=finish-start;exe=a.ngspice.resolve()
    if a.continue_winding_retry:winding_retry(d,exe)
    elif not a.score_only:
        recon=d/"reconstruction";recon.mkdir(exist_ok=True)
        if not a.passives:
            piece=recon/"passive_fixture";piece.mkdir(exist_ok=True)
            subprocess.run([sys.executable,str(Path(__file__).with_name("replay_passive_states.py")),"--case",str(src),
                            "--out",str(piece),"--ngspice",str(exe),"--time-ms","49"],check=True)
            a.passives=piece/"passive_states.json"
        if not a.control:
            from read_regulation_window import snapshot_interrupted_source
            frozen=recon/"primary_snapshot";piece=recon/"controller_fixture"
            snapshot_interrupted_source(src,frozen,cfg["board_sha256"])
            controller=Path(__file__).resolve().parents[1]/"optical_nonlinearity/control_state_restore.py"
            subprocess.run([sys.executable,str(controller),"--source",str(frozen),"--out",str(piece),
                            "--ngspice",str(exe),"--cut-ms","49","--stride","1"],check=True)
            a.control=piece/"controller_state.json"
        for path,name in ((a.passives,"passive_states.json"),(a.control,"controller_state.json")):
            dest=recon/name
            if path.resolve()!=dest.resolve():shutil.copyfile(path,dest)
        passive=json.loads((recon/"passive_states.json").read_text());ctrl=json.loads((recon/"controller_state.json").read_text())
        if (passive["board_sha256"]!=cfg["board_sha256"] or ctrl["board_sha256"]!=cfg["board_sha256"]
                or passive["parent_native_sha256"]!=cfg["case_sha256"] or ctrl["native_log_sha256"]!=sha(src/"case.log")
                or passive["measured_wave_sha256"]!=sha(src/"event_uniform.dat")
                or passive["target_s"]!=start or ctrl["time_absolute_s"]!=start):
            raise ValueError("State reconstructions do not originate from the required native measurement")
        ctrlstates=ctrl["states"];state=dict(passive["initial_condition_netlist_direction"])
        state.update({k:v for k,v in ctrlstates.items() if k.startswith("C")})
        state.update({k:v for k,v in ctrl["primary_reconstruction"].items() if k!="Copto"})
        # The inferred optical current may be slightly negative from differentiation.
        # The independent optical-device replay resolves its near-zero physical state.
        ref=(src/"reference.lib").read_text(encoding="latin1")
        for refname,key in (("C_C18","TL431_C18"),("C_C19","TL431_C19")):
            ref=install_state(ref,refname,ctrlstates[key])
        (d/"reference.lib").write_text(ref,encoding="latin1")
        for n in ("spice.rc",".spiceinit"):shutil.copyfile(src/n,d/n)
        beta=float(re.search(r"^Bchoke .*?I=V\(phi\)\+([\d.eE+-]+)\*V\(phi\)\^3",original,re.M|re.I)[1])
        time=native[:,0];lo=np.searchsorted(time,start-5e-6);hi=np.searchsorted(time,start)
        ti=np.r_[start-5e-6,time[lo:hi],start];ii=np.interp(ti,time,native[:,4]);phi=ii.copy()
        for _ in range(5):phi-=(phi+beta*phi**3-ii)/(1+3*beta*phi**2)
        state["Cflux"]=phi[-1]
        # Half-period winding volt-seconds inferred from L1 flux change and active secondary leg.
        l0=10.8e-6;vx=np.interp(ti,time,native[:,1])+ii*.0062+l0*np.gradient(phi,ti)
        vpri=np.maximum(0,(vx+.66+ii*.02497)*14/5)
        state["Lmag"]=-float(np.trapezoid(vpri,ti))/(2*415.52e-6)
        deck=original[:original.index("\n.tran ")]
        for k,value in state.items():deck=install_state(deck,k,float(value))
        observed_j2=float(np.interp(start,time,native[:,1]))
        deck,n=re.subn(r"^\.ic v\(out\)=\S+ v\(ce\)=\S+",f".ic v(out)={observed_j2:.15g} v(ce)={state['Cout']:.15g}",deck,flags=re.M)
        if n!=1:raise ValueError("Missing initial output constraint")
        replacements=(("Bload out s0 I=(time>0.04000125 && time<0.04400125 ? 1e-9*V(out,s0):5)","Bload out s0 I=5"),
                      ("V=(time<300u ? 5:0)","V=0"),("time>0.1m && v(margin)<0","v(margin)<0"),
                      ("V=(time>0.1m ? v(ilim):0)","V=v(ilim)"),("V=(time>4.36m ? v(simhalt) : 0)","V=v(simhalt)"))
        for old,new in replacements:
            if deck.count(old)!=1:raise ValueError("Unrecognised absolute-time control: "+old)
            deck=deck.replace(old,new)
        signals="v(out) v(mem) v(vcommand) i(vprobe) v(bus) v(servo)"
        deck+=f"\n.option klu\n.tran 55n {stop:.12g} 0 23n uic\n.save {signals} v(guarded)\n.control\nset numdgt=12\nrun\n"
        deck+="let end_time=time[length(time)-1]\nprint end_time\n"
        for name,method,vector in (("return_j2_min","min","v(out)"),("return_j2_max","max","v(out)"),
                ("return_latch_max","max","v(mem)"),("return_choke_peak","max","i(vprobe)"),
                ("return_guard_max","max","v(guarded)"),("return_cmd_min","min","v(vcommand)"),("return_cmd_max","max","v(vcommand)")):
            deck+=f"meas tran {name} {method} {vector} from=0 to={stop:.12g}\n"
        deck+=f"linearize {signals}\nset wr_singlescale\nwrdata replay_uniform.dat {signals}\nquit\n.endc\n.end\n"
        previous_failed=((d/"case.cir").is_file() and (d/"case.cir").read_text(encoding="latin1")==deck
                         and (d/"case.log").is_file() and (d/"conditions.json").is_file()
                         and json.loads((d/"conditions.json").read_text()).get("reference_lib_sha256")==sha(d/"reference.lib")
                         and re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",
                                       (d/"case.log").read_text(encoding="latin1"),re.I))
        if a.observed_scope:
            from opto_probe_equivalence import explicit_led_current
            deck=explicit_led_current(deck).replace(" 0 23n uic"," 0 11.5n uic")
        (d/"case.cir").write_text(deck,encoding="latin1")
        (d/"conditions.json").write_text(json.dumps(dict(initialization_mode="reconstructed_state_replay",
            board_sha256=cfg["board_sha256"],line_V=cfg["line_V"],parent_case_sha256=cfg["case_sha256"],
            parent_reference_sha256=cfg["reference_lib_sha256"],parent_log_sha256=sha(src/"case.log"),parent_true_end_s=last,
            shifted_seconds=start,end_s=stop,case_sha256=sha(d/"case.cir"),reference_lib_sha256=sha(d/"reference.lib"),
            passive_witness_sha256=sha(recon/"passive_states.json"),controller_witness_sha256=sha(recon/"controller_state.json"),
            initialized_capacitor_and_inductor_states=state,observed_J2_V=observed_j2,observed_L1_A=ii[-1],
            carrier_phase_us=0,logical_fault_at_launch_V=float(np.interp(start,time,native[:,2]))),indent=2))
        print("Starting late native return",start,stop,flush=True)
        if a.observed_scope:
            try:simulate(exe,d,"case")
            except RuntimeError:
                body=(d/"case.log").read_text(encoding="latin1")
                if not re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",body,re.I):raise
        else:
            run_conditioned(d,exe,deck,previous_failed)
    m=measures((d/"case.log").read_text(encoding="latin1"))
    complete=m["end_time"]>=stop-1e-9
    score_restored(a,src,d,cfg,native,first,last,start,stop,complete,m)


def run_conditioned(d,exe,deck,previous_failed):
        try:
            if previous_failed:raise RuntimeError("Confirmed identical prior numerical failure")
            simulate(exe,d,"case")
        except RuntimeError:
            msg=(d/"case.log").read_text(encoding="latin1")
            if not re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",msg,re.I):raise
            # The physical LED already contains this 2-ohm series resistance. Its explicit
            # terminal representation removes the zero-volt current probe from the matrix.
            from opto_probe_equivalence import explicit_led_current
            original_attempt=d/"numerical_history"/"late_implicit_led_probe"
            original_attempt.mkdir(parents=True,exist_ok=True)
            for name in ("case.cir","case.log","conditions.json","reference.lib",".spiceinit","spice.rc"):
                shutil.copyfile(d/name,original_attempt/name)
            altered=explicit_led_current(deck)
            if altered.count(" 0 23n uic")!=1:raise ValueError("Missing state replay maximum timestep")
            (d/"case.cir").write_text(altered.replace(" 0 23n uic"," 0 11.5n uic"),encoding="latin1")
            receipt=json.loads((d/"conditions.json").read_text())
            receipt["prior_late_deck_sha256"]=receipt["case_sha256"];receipt["case_sha256"]=sha(d/"case.cir")
            receipt["numeric_retry"]="Original LED 2 ohm anode resistance made explicit; unchanged junction and offset; maximum timestep halved to 11.5 ns."
            (d/"conditions.json").write_text(json.dumps(receipt,indent=2))
            try:
                simulate(exe,d,"case")
            except RuntimeError:
                if not re.search(r"doAnalyses:\s*TRAN:\s*Timestep too small",(d/"case.log").read_text(encoding="latin1"),re.I):
                    raise
                winding_retry(d,exe)

def score_restored(a,src,d,cfg,native,first,last,start,stop,complete,m):
    if not complete and (not (a.allow_partial or a.observed_scope) or (a.publish and not a.observed_scope) or m["end_time"]+start<=last):
        raise ValueError("Incomplete late native segment")
    replay=np.loadtxt(d/"replay_uniform.dat");replay=replay[replay[:,0]<=m["end_time"]+1e-10]
    axis=replay[:,0]+start;names=("J2","latch","Vcommand","choke","bus","servo")
    # Include startup mismatch of the unsaved high-frequency magnetic states separately;
    # the final 1.8 ms before the primary record ends validates the reconstructed state.
    bounds=[("initial_overlap",start,start+.0002),("qualified_overlap",start+.0002,last)]
    stats={};rows=[]
    for title,t0,t1 in bounds:
        bins=np.arange(t0,t1-10e-6,10e-6);ta=native[:,0];group={}
        li=np.searchsorted(ta,bins);ri=np.searchsorted(ta,bins+10e-6)
        lj=np.searchsorted(axis,bins);rj=np.searchsorted(axis,bins+10e-6)
        tmp=[dict(overlap=title,absolute_s=b) for b in bins]
        for idx,name in enumerate(names,1):
            u=np.array([native[l:r,idx].mean() for l,r in zip(li,ri)])
            v=np.array([replay[l:r,idx].mean() for l,r in zip(lj,rj)])
            e=v-u;group[name]=dict(rms=float(np.sqrt(np.mean(e**2))),max_abs=float(np.max(np.abs(e))),
                                   first_bin=float(e[0]),last_bin=float(e[-1]))
            for row,one,two in zip(tmp,u,v):row.update({name+"_original":one,name+"_replay":two})
        stats[title]=group;rows.extend(tmp)
    csvout(d/"overlap_cycle_means.csv",rows)
    q=stats["qualified_overlap"]
    qualified=(q["J2"]["rms"]<=.010 and q["J2"]["max_abs"]<=.030 and q["choke"]["rms"]<=.15 and
               q["servo"]["rms"]<=.025 and q["Vcommand"]["rms"]<=.050 and q["bus"]["rms"]<=.10 and
               q["latch"]["max_abs"]<2.5)
    added=axis>last;joined_t=np.r_[native[:,0],axis[added]];joined_v=np.r_[native[:,1],replay[added,1]]
    recovery=settling(joined_t,joined_v,RESTORE) if complete else None
    if complete and recovery is None:raise ValueError("No sustained final recovery by actual measured end")
    result=dict(board_sha256=cfg["board_sha256"],initialization_mode="reconstructed_state_replay",
                replay_case_sha256=sha(d/"case.cir"),native_recovery_ms=recovery,
                restored_observation_ms=(start+m["end_time"]-RESTORE)*1000,
                complete_return_observation=complete,absolute_native_end_s=start+m["end_time"],
                observed_end_J2_V=float(replay[-1,1]),observed_end_latch_V=float(replay[-1,2]),
                overlap_accepted=bool(qualified),overlap=dict(source_observations_end_s=last,reconstruction_s=start,
                full_overlap_ms=(last-start)*1000,scored_from_s=start+.0002,complete_cycle_means=stats),metrics=m)
    if a.observed_scope and not complete:result["publication_scope"]="observed_return_only"
    (d/"overlap_result.json").write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2),flush=True)
    if not qualified:raise ValueError("Reconstructed continuation does not match the measured overlap")
    if a.publish:publish(src,d,cfg,native,replay,first,result)


if __name__=="__main__":main()
