"""Reproduce the 40 V load-return metrics and plot from source-authenticated samples."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


def write_rows(path,rows,columns=()):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]) if rows else columns);w.writeheader();w.writerows(rows)


def crossings(t,y,bound,high):
    states=y>=bound if high else y<=bound
    j=np.flatnonzero(states[:-1]!=states[1:])
    return t[j]+(bound-y[j])*(t[j+1]-t[j])/(y[j+1]-y[j])


def intervals(t,y,lo,hi=None):
    """Interpolate threshold crossings and return every connected in-band interval."""
    data=[np.array([t[0],t[-1]]),crossings(t,y,lo,True)]
    if hi is not None:data.append(crossings(t,y,hi,False))
    bounds=np.unique(np.concatenate(data)); mid=(bounds[1:]+bounds[:-1])/2
    h=np.interp(mid,t,y)
    active=(h>=lo) if hi is None else (h>=lo)&(h<=hi)
    grouped=[]
    for left,right in zip(bounds[:-1][active],bounds[1:][active]):
        if grouped and left==grouped[-1][1]:grouped[-1]=(grouped[-1][0],right)
        else:grouped.append((left,right))
    return grouped


def combine(info,arrays,role):
    chosen=[q for q in info["sources"] if q["type"]==role]
    segments=[];joins=[]
    for s in chosen:
        wave=arrays[s["key"]]
        if segments:
            previous=segments[-1][1]
            gap=wave[0,0]-previous[-1,0]
            if abs(gap)>1.2e-7:raise ValueError(f"Unobserved {role} interval of {gap:.6g} s at {s['key']}")
            joins.append(dict(signal=role,source=s["key"],absolute_s=float(wave[0,0]),
                              gap_s=float(gap),previous_value=float(previous[-1,1]),new_value=float(wave[0,1])))
            # Preserve the continuous parent up to its genuine endpoint.
            if gap<=1e-14:wave=wave[wave[:,0]>previous[-1,0]]
        segments.append((s,wave))
    if not segments:raise ValueError(f"No {role} data")
    return segments,np.vstack([x[1] for x in segments]),joins


def analyse(directory):
    info=json.loads((directory/"source_provenance.json").read_text())
    f=directory/"scoring_samples.npz"
    with f.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest()!=info["scoring_samples_sha256"]:
            raise ValueError("Scoring waveform hash mismatch")
    with np.load(f,allow_pickle=False) as archive: arrays={k:archive[k] for k in archive}
    plant,wave,pjoins=combine(info,arrays,"plant"); gates,gcombined,gjoins=combine(info,arrays,"gate")
    restore=info["restore_absolute_s"];target=info["stipulated_end_absolute_s"]
    t=(wave[:,0]-restore)*1000;j2=wave[:,1];latch=wave[:,2]
    if abs(t[0])>1e-7:raise ValueError("Restoration coverage does not start at the known step")
    lim=info["thresholds"];lo=lim["J2_lower_V"];hi=lim["J2_upper_V"]
    inband=intervals(t,j2,lo,hi); last=inband[-1] if inband else (None,None)
    ends_inside=bool(lo<=j2[-1]<=hi)
    required=1000*lim["historical_minimum_dwell_s"]
    dwell=last[1]-last[0] if last[0] is not None else 0
    target_reached=bool(target-wave[-1,0]<1e-7)
    historical_criterion=bool(ends_inside and dwell>=required and target_reached)
    bound=lambda instant: lo if abs(np.interp(instant,t,j2)-lo)<abs(np.interp(instant,t,j2)-hi) else hi
    b_rows=[dict(entry_after_restore_ms=a,entry_boundary_V=bound(a) if a>t[0] else None,
             exit_or_observation_end_ms=b,exit_boundary_V=bound(b) if b<t[-1] else None,continuous_dwell_ms=b-a,
             right_censored_by_observation_end=bool(b==t[-1]),historical_minimum_dwell_met=bool(b-a>=required)) for a,b in inband]
    exits=[r for r in b_rows if r["exit_boundary_V"] is not None]
    gt=(gcombined[:,0]-restore)*1000;gv=gcombined[:,1];gate_on=lim["OV_gate_V"]
    on=intervals(gt,gv,gate_on)
    g_rows=[]
    for a,b in on:
        k=np.flatnonzero((gt>=a)&(gt<=b));z=np.asarray([gate_on]) if not len(k) else gv[k]
        p_a=a/1000+restore;p_b=b/1000+restore
        evidence=["Direct" if s["key"]=="new_gate" else "J2-driven reconstruction" for s,_ in gates
                  if s["sample_end_absolute_s"]>p_a and s["start_absolute_s"]<p_b]
        g_rows.append(dict(gate_rise_after_restore_ms=a,gate_fall_or_end_ms=b,pulse_width_us=(b-a)*1000,
             peak_VGS_V=float(z.max()),J2_at_rise_V=float(np.interp(a,t,j2)),J2_at_fall_V=float(np.interp(b,t,j2)),
             reached_half_nominal_12V_gate_swing=bool(z.max()>=6.0),
             previous_rise_interval_ms=(a-g_rows[-1]["gate_rise_after_restore_ms"]) if g_rows else None,
             evidence=" + ".join(dict.fromkeys(evidence)),left_censored=bool(a==gt[0]),right_censored=bool(b==gt[-1])))
    latch_high=intervals(t,latch,lim["latch_V"])
    complete=[row for row in g_rows if not row["left_censored"] and not row["right_censored"]]
    intervals_between_rises=np.diff([row["gate_rise_after_restore_ms"] for row in complete])
    recent=intervals_between_rises[-3:]
    since_fall=float(gt[-1]-complete[-1]["gate_fall_or_end_ms"]) if complete else None
    gate_still_active=bool(gv[-1]>=gate_on)
    m=dict(assessed_board_sha256=info["board_sha256"],date=info["record_date"],load_A=5,J1_V=40,restore_absolute_s=restore,
      J2_initial_V=float(j2[0]),J2_min_V=float(j2.min()),J2_min_time_after_restore_ms=float(t[j2.argmin()]),
      J2_max_V=float(j2.max()),J2_final_V=float(j2[-1]),latch_max_V=float(latch.max()),latch_threshold_V=lim["latch_V"],
      latch_tripped=bool(latch_high),gate_threshold_V=gate_on,observed_gate_pulses=len(on),
      gate_excursions_reaching_half_nominal_12V_swing=sum(x["reached_half_nominal_12V_gate_swing"] for x in g_rows),
      small_threshold_excursions_below_6V=sum(not x["reached_half_nominal_12V_gate_swing"] for x in g_rows),
      direct_gate_pulses=sum("Direct" in x["evidence"] for x in g_rows),
      last_three_completed_rise_to_rise_periods_ms=[float(x) for x in recent],
      last_observed_gate_time_after_restore_ms=float(gt[-1]),gate_active_at_observation_end=gate_still_active,
      uninterrupted_gate_off_time_to_observation_end_ms=0 if gate_still_active else since_fall,
      observed_gate_quiet_time_in_recent_median_periods=(0.0 if gate_still_active else since_fall/float(np.median(recent))) if len(recent) and since_fall is not None else None,
      gate_off_duration_right_censored=not gate_still_active,
      last_gate_rise_after_restore_ms=float(on[-1][0]) if on else None,
      last_gate_fall_or_end_ms=float(on[-1][1]) if on else None,
      band_lower_V=lo,band_upper_V=hi,historical_minimum_dwell_ms=required,
      last_observed_band_exit_ms=exits[-1]["exit_or_observation_end_ms"] if exits else None,
      last_observed_exit_boundary_V=exits[-1]["exit_boundary_V"] if exits else None,
      last_observed_entry_boundary_V=b_rows[-1]["entry_boundary_V"] if b_rows else None,
      last_band_entry_after_restore_ms=last[0],last_interval_exit_or_end_after_restore_ms=last[1],
      last_interval_dwell_ms=dwell,observed_final_point_in_band=ends_inside,
      dwell_through_final_sample_ms=dwell if ends_inside else 0,
      last_observed_absolute_s=float(wave[-1,0]),last_observed_ms_after_restore=float(t[-1]),
      last_native_solver_end_absolute_s=float(plant[-1][0]["native_end_absolute_s"]),
      new_run_native_solver_end_absolute_s=info["new_run"]["native_solver_end_absolute_s"] if info.get("new_run") else None,
      new_run_extension_beyond_sealed_native_ms=info["new_run"]["difference_to_sealed_native_end_ms"] if info.get("new_run") else None,
      new_run_card_end_after_restore_ms=info["new_run"]["requested_native_card_end_after_restore_ms"] if info.get("new_run") else None,
      new_run_card_end_reached=info["new_run"]["requested_native_card_end_reached"] if info.get("new_run") else None,
      new_run_termination=info["new_run"]["termination"] if info.get("new_run") else None,
      requested_end_absolute_s=target,requested_end_after_restore_ms=(target-restore)*1000,
      reached_requested_end=target_reached,historical_100us_finite_window_rule_pass=historical_criterion,
      historical_rule_settling_after_restore_ms=last[0] if historical_criterion else None,
      continuous_band_observation_right_censored=ends_inside,
      end_was_early_censored_by_solver=not target_reached,
      termination=plant[-1][0]["solver"])
    return info,m,plant,gates,b_rows,g_rows,pjoins+gjoins


def plot(out,info,m,plant,gates):
    restore=m["restore_absolute_s"]; direct=next((s["start_absolute_s"] for s,_ in gates if s["key"]=="new_gate"),None)
    end=m["last_observed_ms_after_restore"];target=m["requested_end_after_restore_ms"]
    teal="#165c70"; blue="#215f9c"; orange="#ad5809"; charcoal="#343942"; green="#e5eee7"
    # An overview shares its axis with the actual gate and overload latch. A second
    # aligned column resolves the last crossings or the latest measured clamp cycle.
    fig,axs=plt.subplots(3,2,figsize=(10,5.6),sharex="col",gridspec_kw={"height_ratios":[2.8,1.05,.75],"width_ratios":[1.8,1]},layout="constrained")
    pivot=m["last_band_entry_after_restore_ms"] or end
    zoom_left=max(0,min(pivot-1.6,end-2.0))
    zoom_right=min(target,max(pivot+2.0,end if not m["reached_requested_end"] else pivot+2.0))
    if zoom_right-zoom_left<.5:zoom_left=max(0,zoom_right-.5)
    for col,(left,right) in enumerate(((0,target),(zoom_left,zoom_right))):
        axj,axg,axl=axs[:,col]
        axj.axhspan(m["band_lower_V"],m["band_upper_V"],color=green,zorder=0)
        for ax in axs[:,col]:
            ax.set_xlim(left,right)
            ax.grid(axis="y",color="#dddddd",linewidth=.55)
            ax.spines["top"].set_visible(False);ax.spines["right"].set_visible(False)
            ax.tick_params(labelsize=8)
            if end<right-.001:ax.axvspan(end,right,color="#ececed",zorder=-1)
        for s,w in plant:
            x=(w[:,0]-restore)*1000
            axj.plot(x,w[:,1],color=teal,lw=1)
            axl.plot(x,w[:,2],color=charcoal,lw=1)
        for s,w in gates:
            x=(w[:,0]-restore)*1000
            measured=s["key"]=="new_gate"
            axg.plot(x,w[:,1],color=blue if measured else orange,lw=1.05,
                     alpha=1 if measured else .86)
        axg.axhline(m["gate_threshold_V"],color="0.5",lw=.6,ls=":")
        axl.axhline(m["latch_threshold_V"],color="0.5",lw=.6,ls=":")
        axg.set_ylim(-.5,13.3);axg.set_yticks([0,5,10])
        axl.set_ylim(-.4,5.3);axl.set_yticks([0,2.5,5])
        axl.set_xlabel("Time after 5 A restoration (ms)",fontsize=9)
        if direct:
            gate_start=(direct-restore)*1000
            if left<gate_start<right:axg.axvline(gate_start,color=".55",lw=.7,ls="--")
        if left<=pivot<=right:
            axj.axvline(pivot,color=charcoal,lw=.7,ls=":")
        if col:
            axj.set_ylim(min(11.86,m["band_lower_V"]-.01),max(12.20,m["band_upper_V"]+.02))
            axj.set_title(f"Last observed in-band entry at {pivot:.3f} ms",fontsize=10,loc="left")
        else:
            axj.set_ylim(min(11.3,m["J2_min_V"]-.025),max(12.215,m["J2_max_V"]+.025))
            axj.set_title("Full requested interval",fontsize=10,loc="left")
            axj.set_ylabel("J2 (V)");axg.set_ylabel("OV VGS (V)");axl.set_ylabel("Latch (V)")
        if end<right-.1 and right-end>=1:
            axj.text((end+right)/2,.1,"Unobserved",ha="center",va="bottom",fontsize=8,color=".35",transform=axj.get_xaxis_transform())
    heading="40 V load return" if info.get("selected_reference")!="primary" else "40 V load return · Norton-winding sensitivity"
    fig.suptitle(heading+" · Layout FW8 "+info["board_sha256"][:12]+" · 5 A, room temperature · 4 Dec 2026",fontsize=12)
    handles=[Line2D([0],[0],color=teal,label="Switched J2"),Line2D([0],[0],color=green,lw=8,label="11.88–12.12 V"),
             Line2D([0],[0],color=orange,label="J2-driven OV gate")]
    if direct:handles.append(Line2D([0],[0],color=blue,label="Direct switched OV gate"))
    fig.legend(handles=handles,loc="outside lower center",ncols=len(handles),frameon=False,fontsize=8)
    fig.savefig(out/"40V_load_return.png",dpi=165,bbox_inches="tight")
    fig.savefig(out/"40V_load_return.pdf",bbox_inches="tight")
    plt.close(fig)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--data",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    inf,m,plant,gate,b,g,joins=analyse(a.data)
    (a.out/"return_metrics.json").write_text(json.dumps(m,indent=2,allow_nan=False)+"\n")
    write_rows(a.out/"return_metrics.csv",[m]);write_rows(a.out/"band_intervals.csv",b)
    write_rows(a.out/"OV_gate_pulses.csv",g,["gate_rise_after_restore_ms","gate_fall_or_end_ms","pulse_width_us"])
    write_rows(a.out/"history_joins.csv",joins);plot(a.out,inf,m,plant,gate)
    print(json.dumps(m,indent=2))


if __name__=="__main__":main()
