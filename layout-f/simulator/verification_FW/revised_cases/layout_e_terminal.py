"""Repeat the archived Layout E stage without changing its circuit, solver or historical measurements."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import numpy as np


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def numeric(token):
    p=re.fullmatch(r"([+-]?[.\deE+-]+)(meg|[unpfmk]?)",token,re.I)
    if not p:raise ValueError(token)
    return float(p[1])*{"":1,"u":1e-6,"n":1e-9,"p":1e-12,"f":1e-15,"m":1e-3,"k":1e3,"meg":1e6}[p[2].lower()]


def ranges(log):
    return {k.lower():float(v) for k,v in re.findall(r"(?im)^(\w+)\s*=\s*([-+.\deE]+)",log)}


def write(path,rows):
    with path.open("w",encoding="utf-8",newline="") as file:
        w=csv.DictWriter(file,rows[0]);w.writeheader();w.writerows(rows)


def prepared(text):
    caps=["Cout",*(f"Cextra{i}" for i in range(4)),"Cinput","Cc5","Cc6","Cdec1","Cdec2","Cboot1","Cboot2","Cpri","Csn"]
    inductors=["Lout","Lmag","Lleak","Lbulkesl","Lsource"]
    saves={"i(lsource)","v(connector)","i(vaux)","v(aux)","v(out)","v(s0)","v(terminal)","i(vinput)"}
    components=[];groups={"bank":[],"other":[],"lead":[]}
    for k in caps+inductors:
        line=re.search(r"(?im)^"+k+r"\s+(\S+)\s+(\S+)\s+(\S+)",text)
        if not line:raise ValueError(k)
        a,b,v=line.groups();value=numeric(v)
        if k.startswith("C"):
            for n in (a,b):
                if n!="0":saves.add(f"v({n})")
            drop=f"v({a})" if b=="0" else f"(v({a})-v({b}))"
        else:
            drop=f"i({k.lower()})";saves.add(drop)
        group="lead" if k=="Lsource" else "bank" if k=="Cout" or k.startswith("Cextra") else "other"
        groups[group].append(f"({.5*value:.15g}*{drop}^2)")
        components.append(dict(part=k,node1=a,node2=b,SI_value=value,energy_group=group))
    for name in ("Rsource","Lsource","Vreference","Vaux","Iload"):
        if not re.search(r"(?im)^"+name+r"\s",text):raise ValueError(name)
    if not all(re.search(pattern,text,re.I|re.M) for pattern in (
            r"^Rf1 out fbref 38k\s*$",r"^Rf3 out leda 820\s*$",
            r"^Rcontact connector bus 10m\s*$",r"^Rsource terminal source_l 20m\s*$")):
        raise ValueError("Check old input contact and physical secondary input paths before rescoring")
    if text.count("\n.control")!=1 or text.count("\nquit\n.endc")!=1:raise ValueError("Unexpected control structure")
    text=text.replace("\n.control","\n.save "+" ".join(sorted(saves))+"\n.control",1)
    additions=["set numdgt=16","set wr_singlescale",*[f"let audit_{n}="+"+".join(g) for n,g in groups.items()],
        "let audit_j1=v(connector)*i(lsource)","let audit_j7=-v(aux)*i(vaux)",
        "let audit_j2=5*(v(out)-v(s0))","let audit_source=-v(terminal)*i(vinput)",
        "let audit_wire=.02*i(lsource)^2",
        "let audit_sec=(v(out)-v(s0))*((v(out)-v(fbref))/38000+(v(out)-v(leda))/820)",
        "wrdata terminal_and_storage.dat audit_j1 audit_j7 audit_j2 audit_source audit_wire audit_sec audit_bank audit_other audit_lead"]
    return text.replace("\nquit\n.endc","\n"+"\n".join(additions)+"\nquit\n.endc",1),components


def main(args):
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    exe=args.ngspice.resolve()
    with args.baseline.open(encoding="utf-8-sig") as file:baseline={int(r["input_V"]):r for r in csv.DictReader(file)}
    aggregate=[]
    for v in args.lines:
        src=args.source_dir/f"{v}V";dest=out/f"{v}V";dest.mkdir(exist_ok=True)
        cfg=json.loads((src/"status.json").read_bytes());record=ranges((src/"run.log").read_text())
        if cfg["code"]!=0 or abs(cfg["end_s"]-.00055)>1e-10:raise ValueError("Archive is incomplete")
        deck=(src/"case.cir").read_text(encoding="latin1");assembled,elements=prepared(deck)
        target=dest/"case.cir";target.write_text(assembled,encoding="latin1")
        for n in (".spiceinit",*(p.name for p in src.glob("*.lib"))):
            shutil.copyfile(src/n,dest/n)
        shutil.copyfile(src/"spice.rc" if (src/"spice.rc").is_file() else src/".spiceinit",dest/"spice.rc")
        stamp=dict(source_PCB=cfg["board_sha256"],source_deck_sha256=sha(src/"case.cir"),
            original_log_sha256=sha(src/"run.log"),measured_deck_sha256=sha(target),
            ngspice_sha256=sha(exe),includes={p.name:sha(p) for p in dest.glob("*.lib")})
        auth=dest/"input_receipt.json"
        cached=auth.is_file() and json.loads(auth.read_bytes())==stamp and (dest/"terminal_and_storage.dat").is_file()
        if not cached:
            run=subprocess.run([str(exe),"-b","-o","run.log","case.cir"],cwd=dest,stdout=subprocess.DEVNULL,
                               creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
            log=(dest/"run.log").read_text(errors="replace")
            measures=ranges(log)
            if run.returncode or re.search(r"(?im)^error:|timestep too small|simulation\(s\) aborted",log) or abs(measures.get("end_time",0)-.00055)>1e-10:
                raise ValueError(f"{v} V replay incomplete")
            # Compare at the text precision of the original ngspice MEAS log.
            for key in ("pin","paux","psrc","voutavg","ilavg","pds","pcapesr"):
                if abs(measures[key]-record[key])>max(.0003,.0001*abs(record[key])):raise ValueError((v,key,measures[key],record[key]))
            auth.write_text(json.dumps(stamp,indent=2))
        # Retain hashes of the actual waveforms and solver initialization.
        # Caches from the original endpoint replay acquire this receipt once.
        raw=dest/"terminal_and_storage.dat"
        capture=dict(run_log_sha256=sha(dest/"run.log"),waveform_sha256=sha(raw),
                     initialization_sha256={k:sha(dest/k) for k in (".spiceinit","spice.rc")})
        capture_path=dest/"output_receipt.json"
        if cached and capture_path.exists() and json.loads(capture_path.read_bytes())!=capture:
            raise ValueError(f"{v} V output capture changed after qualification")
        data=np.loadtxt(raw)
        a,b=450e-6,550e-6;t=data[:,0]
        if t[0]>a or t[-1]<b-1e-12 or not np.all(np.diff(t)>=0):raise ValueError("Adaptive data do not span the measurement window")
        middle=(t>a)&(t<b);axis=np.r_[a,t[middle],b]
        wave=np.array([np.r_[np.interp(a,t,y),y[middle],np.interp(b,t,y)] for y in data[:,1:].T])
        ports=[float(np.trapezoid(y,axis)/(b-a)) for y in wave[:6]]
        j1,j7,j2,pin,wire,secondary=ports
        # E fixes the bench source to the nominal line. Recover its J1 voltage
        # from simultaneous connector power and source current in the untapped
        # series test lead. At 5 A output these samples stay away from zero.
        current=wave[3]/v
        if np.min(current)<=1e-5:raise ValueError("Check connector-voltage reconstruction at zero current")
        j1v=float(np.trapezoid(wave[0]/current,axis)/(b-a))
        # Compare independent quadratures with the original scope. J2's
        # archived printed average voltage has only five significant digits.
        for observed,published in ((pin,record["pin"]),(j7,record["paux"]),(j2,5*record["voutavg"]),
                                   (wire,record["psrc"]),(.5*wire,record["pcontact"])):
            if abs(observed-published)>max(.0003,abs(published)*.00001):
                raise ValueError(f"{v} V capture does not reproduce original power probes")
        energy=[float((y[-1]-y[0])/(b-a)) for y in wave[6:]]
        bank,other,lead=energy;board_store=bank+other
        # A separate current balance predicts the output bank's charge change.
        # The old deck has only the 5 A load and RF1/RF3 on the J2 rail.
        predicted_bank=(record["ilavg"]-5)*(j2/5)-secondary
        if abs(predicted_bank-bank)>.001:raise ValueError(("output-capacitor current balance",v,predicted_bank,bank))
        terminal_error=pin-j1-wire-lead
        if abs(terminal_error)>.001:raise ValueError(("lead energy balance",v,terminal_error))
        e=baseline[v];historical=float(e["updated_full_loss_estimate_W"])
        historical_raw=float(e["routed_main_W"])+float(e["routed_aux_W"])-float(e["routed_load_W"])
        certified=j1+j7-j2-board_store
        previous_residual=historical-historical_raw
        board_residual=historical-certified
        row=dict(input_V=v,source_board_sha256=cfg["board_sha256"],native_deck_sha256=stamp["source_deck_sha256"],
            observed_deck_sha256=stamp["measured_deck_sha256"],waveform_sha256=capture["waveform_sha256"],
            ngspice_sha256=stamp["ngspice_sha256"],from_us=450,to_us=550,
            external_source_W=pin,external_source_set_V=v,simulated_mean_J1_V=j1v,
            simulated_board_J1_W=j1,simulated_gateJ7_W=j7,simulated_J2_W=j2,
            test_lead_R_W=wire,test_lead_L_storage_rate_W=lead,external_source_closure_residual_W=terminal_error,
            old_stage_onboard_input_contact_W=.5*wire,old_stage_J2_feedback_draw_W=secondary,
            output_cap_storage_rate_W=bank,KCL_estimated_bank_rate_W=predicted_bank,
            KCL_minus_capacitor_endpoint_W=predicted_bank-bank,
            other_board_storage_rate_W=other,total_board_storage_rate_W=board_store,
            partial_native_board_loss_W=certified,archived_routed_stage_raw_W=historical_raw,
            inherited_E_system_loss_W=historical,original_E_residual_W=previous_residual,
            residual_using_board_boundary_and_storage_W=board_residual,
            additive_residual_correction_W=board_residual-previous_residual,
            external_lead_energy_window_us=100,archived_ngspice_psrc_W=record["psrc"])
        aggregate.append(row);write(out/"layout_E_boundary_and_storage.csv",aggregate)
        endpoint_rows=[dict(group=name,start_J=float(y[0]),end_J=float(y[-1])) for name,y in zip(("output bank","other board","external test lead"),wave[6:])]
        write(dest/"energy_endpoints.csv",endpoint_rows);write(dest/"included_energy_elements.csv",elements)
        capture_path.write_text(json.dumps(capture,indent=2))
        print(v,row,flush=True)


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    for n in ("source-dir","baseline","out","ngspice"):q.add_argument("--"+n,type=Path,required=True)
    q.add_argument("--lines",type=int,nargs="+",default=[40,50,60]);main(q.parse_args())
