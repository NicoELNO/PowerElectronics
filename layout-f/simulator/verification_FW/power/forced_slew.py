"""Replay the three worst package-slew witnesses with the intrinsic diode state retained."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import numpy as np

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def replay(src,case,out,ng,board,line):
    name={"original":"case.cir","gear":"retry_gear.cir","klu":"retry_klu.cir"}[case["solver_attempts"].split("/")[-1]]
    seed=src/name
    body=seed.read_text(encoding="latin1")
    if board not in body:raise ValueError(f"{seed} belongs to another PCB.")
    converged=None
    for attempt in ("matched","repeat","klu"):
        folder=out/line/attempt;folder.mkdir(parents=True,exist_ok=True)
        for f in [*src.glob("*.lib"),src/".spiceinit",src/"spice.rc"]:
            if f.is_file():shutil.copyfile(f,folder/f.name)
        deck=folder/"case.cir"
        if attempt=="klu":
            trial,n=re.subn(r"(?m)^\.control\s*\n",".control\noption klu\n",body,count=1)
            if n!=1:raise RuntimeError("Unknown ngspice control section.")
            deck.write_text(trial,encoding="latin1")
        else:shutil.copyfile(seed,deck)
        log=folder/"run.log";wave=folder/"traces.dat"
        if wave.is_file():wave.unlink()
        rc=subprocess.run([ng,"-b","-o",log.name,deck.name],cwd=folder,stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
        output=log.read_text(errors="replace") if log.is_file() else ""
        error=re.search(r"timestep too small|aborted|fatal error|^error:",output,re.I|re.M)
        if rc.returncode==0 and not error and wave.exists():
            table=np.loadtxt(wave)
            if table.ndim==2 and table.shape[1]>=24 and table[-1,0]>=5.6499e-6:
                converged=(attempt,folder,table);break
        # A failed attempt's log and partial waveform remain in its own directory.
    if converged is None:raise RuntimeError(f"No complete retry for {line}/{case['name']}")
    attempt,folder,x=converged
    t=x[:,0];dt=np.diff(t);allow=dt>5e-15
    slew=np.diff(x[:,3:5],axis=0)[allow]/dt[allow,None]*1e-9
    loc,side=np.unravel_index(np.argmax(slew),slew.shape)
    k=np.flatnonzero(allow)[loc]
    device=("Q1","Q2")[side] if "LpcV1 bus" in body else ("Q3","Q4")[side]
    di=x[:,19+side];v=x[:,1+side]
    cut=(t>=t[k]-10e-9)&(t<=t[k+1]);span=(t>=t[k]-25e-9)&(t<=t[k]+25e-9)
    cols=np.column_stack([t[span],x[span,3+side],v[span],di[span],x[span,21+side]])
    with (folder/"switch_witness.csv").open("w",encoding="utf-8",newline="") as handle:
        writer=csv.writer(handle)
        writer.writerow(("time_s","physical_terminal_VDS_V","die_VDS_V","intrinsic_diode_A","intrinsic_diode_charge_C","board_sha256"))
        writer.writerows((*[format(value,".11g") for value in sample],board) for sample in cols)
    row=dict(board_sha256=board,J1_V=int(line[:-1]),reference=device,family=case["fixture"],fixture=case["name"],
            source_solver=case["solver_attempts"],replay_solver=attempt,case_sha256=sha(folder/"case.cir"),end_s=t[-1],
            terminal_rising_V_ns=float(slew[loc,side]),die_same_step_rising_V_ns=(v[k+1]-v[k])/dt[k]*1e-9,
            maximum_rising_die_V_ns_in_selected_fixture=float((np.diff(x[:,1:3],axis=0)[allow]/dt[allow,None]*1e-9).max()),
            source_terminal_rising_V_ns=case["lead_max_rising_V_per_ns"],source_terminal_rising_1ns_V_ns=case["lead_rising_1ns_window_V_per_ns"],
            witness_ns=t[k]*1e9,solver_interval_ps=dt[k]*1e12,body_diode_A_before=di[k],body_diode_A_after=di[k+1],
            preceding_10ns_body_min_A=di[cut].min(),preceding_10ns_body_max_A=di[cut].max(),
            diode_rate_A_per_us=(di[k+1]-di[k])/dt[k]*1e-6,terminal_V_at_witness=x[k,3+side],die_V_at_witness=v[k])
    (folder/"witness_result.json").write_text(json.dumps({k:float(v) if isinstance(v,np.floating) else v for k,v in row.items()},indent=2))
    csvpath=folder/"switch_witness.csv"
    if not csvpath.is_file() or csvpath.stat().st_size<256:raise ValueError("No retained witness window")
    (folder/"traces.dat").unlink()
    return row

def plot_witnesses(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with (out/"body_diode_slew.csv").open() as f:
        rows=list(csv.DictReader(f))
    fig,axes=plt.subplots(2,3,figsize=(11.2,5.5),sharex=True,layout="constrained")
    fig.suptitle("Bridge double-pulse trials · physical lead and modelled die · Layout F "+rows[0]["board_sha256"][:12])
    for column,r in enumerate(rows):
        x=np.genfromtxt(out/(r["J1_V"]+"V")/r["replay_solver"]/"switch_witness.csv",delimiter=",",names=True)
        t=x["time_s"]*1e9-float(r["witness_ns"])
        top,bottom=axes[:,column]
        top.plot(t,x["physical_terminal_VDS_V"],label="Package terminals",color="#275b88")
        top.plot(t,x["die_VDS_V"],label="Intrinsic die",color="#c26122")
        bottom.plot(t,1000*x["intrinsic_diode_A"],color="#3d7162")
        top.set_title(f'{r["J1_V"]} V input, {r["reference"]}',fontsize=10)
        bottom.set_xlabel("Time from maximum terminal slope (ns)",fontsize=8)
        if column==0:
            top.legend(fontsize=8);top.set_ylabel("Drain-source voltage (V)")
            bottom.set_ylabel("Intrinsic diode current (mA)")
        for ax in (top,bottom):
            ax.axvline(0,color="#485256",lw=.8,ls="--");ax.spines[["top","right"]].set_visible(False)
            ax.grid(axis="y",alpha=.22);ax.set_xlim(-4,4)
    fig.savefig(out/"body_diode_slew.png",dpi=180)
    plt.close(fig)

def score_recovery_edges(forced, output, cases, board):
    edges=[]
    for case in cases:
        loc=forced/case['Vin']/case['fixture']/case['name']
        with (loc/'recovery_edges.csv').open(encoding='utf-8',newline='') as source:
            group=list(csv.DictReader(source))
        if not group or any(row['board_sha256']!=board for row in group):
            raise ValueError(f'Incomplete native recovery data in {loc}')
        edges.extend(dict(fixture=case['fixture'],case=case['name'],**row) for row in group)
    def save(name,data):
        with (output/name).open('w',encoding='utf-8',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=data[0]);writer.writeheader();writer.writerows(data)
    save('all_recovery_edges.csv',edges)
    measurements=[]
    for line in (40,50,60):
        for node in ('package','die'):
            line_edges=[r for r in edges if float(r['J1_V'])==line and r['node']==node]
            for metric in ('average_10_90_V_per_ns','raw_rising_peak_inside_traversal_V_per_ns'):
                worst=max(line_edges,key=lambda r:float(r[metric]))
                value=float(worst[metric])
                measurements.append(dict(board_sha256=board,J1_V=line,node=node,recorded_edges=len(line_edges),metric=metric,
                    value_V_per_ns=value,arithmetic_margin_to_12_V_per_ns=12-value,device=worst['device'],fixture=worst['fixture'],
                    case=worst['case'],t10_s=worst['t10_s'],t90_s=worst['t90_s'],
                    device_diode_A_at_10pct=worst['device_diode_A_at_10pct'],device_diode_A_at_90pct=worst['device_diode_A_at_90pct'],
                    scope='All complete rising terminal or die traversals on native samples. Average slope uses the industry 10-90% method. ST gives a conditional diode-recovery rating; no unconditional package-slew verdict is implied.'))
    save('recovery_edge_envelope.csv',measurements)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("board","forced","out"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--ngspice",required=True)
    a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    board=sha(a.board);ng=str(Path(shutil.which(a.ngspice) or a.ngspice).resolve())
    with (a.forced/"bridge_forced_results.csv").open() as f:raw=list(csv.DictReader(f))
    if any(r["board_sha256"]!=board or r["convergence"]!="complete" for r in raw):raise ValueError("Incomplete or mismatched main forced results")
    results=[]
    for line,n in (("40V",2),("50V",2),("60V",17)):
        cases=[r for r in raw if r["Vin"]==line]
        if len(cases)!=n:raise ValueError(f"{line}: expected {n} forced cases, received {len(cases)}")
        worst=max(cases,key=lambda r:float(r["lead_max_rising_V_per_ns"]))
        row=replay(a.forced/line/worst["fixture"]/worst["name"],worst,out,ng,board,line)
        row["all_fixtures_max_rising_die_V_ns"]=max(float(r["die_max_rising_V_per_ns"]) for r in cases)
        row["ST_conditional_diode_recovery_slew_V_ns"]=12.0
        row["scope"]="Raw package peak and simultaneous intrinsic diode state; 12 V/ns is the conditional ST recovery rating."
        results.append(row)
        with (out/"body_diode_slew.csv").open("w",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=row);w.writeheader();w.writerows(results)
        print(line,row["reference"],row["terminal_rising_V_ns"],row["die_same_step_rising_V_ns"],flush=True)
    plot_witnesses(out)
    score_recovery_edges(a.forced,out,raw,board)
if __name__=="__main__":main()
