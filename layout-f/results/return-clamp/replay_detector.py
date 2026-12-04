"""Replay only the exact optical/window electronics against the observed 40 V continuation."""
import hashlib,json,re,shutil,subprocess,sys
from pathlib import Path
import numpy as np

import argparse
from analysis_common import first_order,read_observation

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--source",type=Path,default=Path(__file__).resolve().parent/"source")
p.add_argument("--out",type=Path,required=True)
p.add_argument("--ngspice",type=Path,required=True)
a=p.parse_args()
source=a.source/"native"
target=a.out;target.mkdir(exist_ok=True,parents=True)
cfg=json.loads((source/"conditions.json").read_text())
filehash=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
for fn,key in (("case.cir","case_sha256"),("reference.lib","reference_lib_sha256")):
    if filehash(source/fn)!=cfg[key]:raise ValueError("Wrong source "+fn)
end=float(re.search(r"^end_time\s*=\s*(\S+)",(source/"case.log").read_text(),re.M)[1])
orig=read_observation(a.source,"native");orig=orig[orig[:,0]<=end]
deck=(source/"case.cir").read_text()
deck=deck[deck.index(".include reference.lib"):deck.index("* UC3825A fault memory.")]
for name in ("spice.rc",".spiceinit","reference.lib"):shutil.copyfile(source/name,target/name)
np.savetxt(target/"vout.dat",orig[:,:2],fmt="%.13g")
signals="v(vcommand) v(servo) v(fwovgate) v(fwuvgate) v(leda) v(fwcmdcap1) v(fwovref) v(fbk) v(fwovdrain) v(led_current_as_volts) v(fbref) v(fbcomp) v(fwcmdcap2) v(opto) v(accp) v(accn) v(internal) v(fwuvref) v(fwuvdrain) v(xtl431.2) v(xtl431.3) v(xtl431.4)"
model=("Same 40 V detector, driven from original switched J2\nVreference s0 0 0\nAdrive [out] waveform\n"
       '.model waveform filesource(file="vout.dat" amploffset=[0] amplscale=[1] amplstep=false)\n'+deck+
       f"\n.options reltol=1e-3 abstol=1e-8 vntol=1e-5 rshunt=1e12 gmin=1e-10 method=gear maxord=2 itl4=200\n.save {signals}\n"
       f".tran 110n {orig[-1,0]:.14g} 0 110n uic\n.control\nset numdgt=12\nrun\nset wr_singlescale\nwrdata detector.dat {signals}\nquit\n.endc\n.end\n")
(target/"case.cir").write_text(model)
ng=a.ngspice.resolve()
subprocess.run([str(ng),"-b","-o","case.log","case.cir"],cwd=target,check=True,
               creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0),stdout=subprocess.DEVNULL)
out=np.loadtxt(target/"detector.dat");t,cmd,servo,gate,uvgate,leda,cf3,ovref,fbk,ovdrain,led,fbref,fbcomp,c2,opto,accp,accn,internal,uvref,uvdr,tlv2,tlv3,tlv4=out.T
if abs(t[-1]-orig[-1,0])>1e-9:raise ValueError("Short driven detector run")
sel=t>1e-4;cmd_err=(cmd-np.interp(t,orig[:,0],orig[:,3]))[sel];servo_err=(servo-np.interp(t,orig[:,0],orig[:,6]))[sel]
active=gate>2.8
intervals=np.flatnonzero(active[1:]!=active[:-1])+1
events=[]
for lo,hi in zip(intervals[::2],intervals[1::2]):
    sl=slice(lo,hi+1);j2=np.interp(t[sl],orig[:,0],orig[:,1]);event=dict(assertion_ms=(.049-.04400125+t[lo])*1000,
         release_ms=(.049-.04400125+t[hi])*1000,J2_at_assert_V=j2[0],J2_at_release_V=j2[-1],gate_peak_V=np.max(gate[sl]),
         peak_pull_down_A=np.max((fbk[sl]-ovdrain[sl])/47),peak_LED_A=np.max(led[sl]))
    events.append(event)
outcome=dict(assessed_board_sha256=cfg["board_sha256"],source_case_sha256=cfg["case_sha256"],observed_log_sha256=filehash(source/"case.log"),
             observed_wave_sha256=json.loads((a.source/"manifest.json").read_text())["raw_native_dat_sha256"],source_real_end_s=end,origin_abs_s=.049,
             checked_after_first_s=1e-4,command_rms_difference_V=float(np.sqrt((cmd_err**2).mean())),command_peak_difference_V=float(np.abs(cmd_err).max()),
             servo_rms_difference_V=float(np.sqrt((servo_err**2).mean())),UV_min_Vgs_after_return_min_V=float((uvgate-leda)[t>.0021].min()),OV_gate_events=events)
(target/"result.json").write_text(json.dumps(outcome,indent=2))
cut=.054-.049
at=lambda y:float(np.interp(cut,t,y))
states=dict(Cf1=at(fbref-fbcomp),Cf2=at(cmd),Ccmdadd1=at(cf3),Ccmdadd2=at(c2),Copto=at(opto),
            Cacc_sense=at(accp),Cacc_pole=at(internal),Cacc_int=at(accn-servo),Cuvref=at(uvref),
            Covref=at(ovref),Covgs=at(gate),Covgd=at(gate-ovdrain),Covds=at(ovdrain),
            Cuvgs=at(uvgate-leda),Cuvgd=at(uvgate-uvdr),Cuvds=at(uvdr-leda),
            TL431_C18=at(tlv2),TL431_C19=at(tlv3-tlv4),fbref=at(fbref),fbk=at(fbk),leda=at(leda),servo=at(servo),led_current=at(led))
ic=cfg["initialized_capacitor_and_inductor_states"];nt=orig[:,0];vv=orig[:,1];cc=orig[:,3];ser=orig[:,6]
inter=lambda y:float(np.interp(cut,nt,y))
ds=lambda y:(np.interp(cut+55e-9,nt,y)-np.interp(cut-55e-9,nt,y))/110e-9
v3=inter(first_order(nt,cc,.010725,ic["Ccmdadd1"]));v4=inter(first_order(nt,cc,475*51e-9,ic["Ccmdadd2"]))
vp=inter(first_order(nt,vv*10000/47999.5,37999.5*10000/47999.5*1e-7,ic["Cacc_sense"]))
vc=inter(cc);vs=inter(ser); primary=dict(Cf2=vc,Ccmdadd1=v3,Ccmdadd2=v4,Cacc_sense=vp,Cacc_pole=vs,Cacc_int=vp-(vs/1e6+1.5915e-9*ds(ser))/.1-vs)
ctrl=dict(board_sha256=cfg["board_sha256"],native_log_sha256=outcome["observed_log_sha256"],source_deck_sha256=cfg["case_sha256"],
          parent_initial_absolute_s=.049,time_absolute_s=.054,state_convention="capacitor voltage is its first native node minus its second; Copto is volts at opto, numerically collector A",
          observed_J2_V=inter(vv),observed_choke_A=inter(orig[:,4]),observed_latch_V=inter(orig[:,2]),states=states,primary_reconstruction=primary,
          operating_state_at_cut=dict(OV_gate_V=at(gate),UV_gate_source_V=at(uvgate-leda),native_observed_VCOMMAND_V=vc,controller_replayed_VCOMMAND_V=at(cmd),optical_LED_A=at(led)))
(target/"controller_state_54ms.json").write_text(json.dumps(ctrl,indent=2))
print(json.dumps(outcome,indent=2))
