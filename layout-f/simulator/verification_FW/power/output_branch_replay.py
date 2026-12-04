"""Replay the three native full-load power stages with the extracted five-port capacitor access."""
import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE=Path(__file__).resolve().parent
CAPS=("C3","C7","C8","C9","C10")


def write(path,rows):
    with path.open("w",encoding="utf-8",newline="") as file:
        wr=csv.DictWriter(file,fieldnames=rows[0]);wr.writeheader();wr.writerows(rows)


def run(entry):
    line,seed,exe,out,m=entry
    c=out/str(line);c.mkdir(parents=True,exist_ok=True)
    circuit=(seed/"case.cir").read_text(encoding="latin1").split(".control")[0]
    circuit=re.sub(r"(?m)^\.save[^\n]*\n","",circuit)
    # Keep physical output current sources on the original common J2 rail. Insert differential feed+return only for AC capacitor branches.
    resist=np.array(m["R20_mohm"])*.001*(1+.00393*(100-20))
    induct=np.array(m["L_nH"])*1e-9
    extra=[]
    for i,ref in enumerate(CAPS):
        resistance="Resr" if i==0 else f"Rextra{i-1}"
        circuit,n=re.subn(rf"(?m)^({resistance}) out (\w+) (\S+)",rf"\1 local_cap{i} \2 \3",circuit)
        assert n==1
        extra.append(f"Vcap{i} out access{i}_0 0")
        for j in range(len(CAPS)):
            extra.append(f"Hcap{i}_{j} access{i}_{j} access{i}_{j+1} Vcap{j} {resist[i,j]:.12g}")
        extra.append(f"Lcap{i} access{i}_5 local_cap{i} {induct[i,i]:.12g}")
    for i in range(len(CAPS)):
        for j in range(i):
            coupling=induct[i,j]/np.sqrt(induct[i,i]*induct[j,j])
            extra.append(f"Kcap{i}_{j} Lcap{i} Lcap{j} {coupling:.12g}")
    for label,part in (("T1S1","Rsu"),("T1S2","Rsl")):
        detail=re.search(rf"(?m)^{part} (\w+) (\w+) (\S+)",circuit)
        first,second,ohms=detail.groups()
        extra.append(f"B{label}_sense w{label} 0 V=(V({first})-V({second}))/{ohms}")
    vectors=[*(f"i(vcap{i})" for i in range(5)),"i(lout)","i(lleak)","v(wt1s1)","v(wt1s2)","v(out)"]
    circuit=circuit.replace("\n.tran ","\n"+"\n".join(extra)+"\n.tran ")
    assert "Lcap4 " in circuit
    # Export ten cycles on the native uniform output grid. Direct RMS uses the adaptive time points.
    circuit+="\n.save "+" ".join(vectors)+"\n.control\nset numdgt=12\nrun\n"
    circuit+="let end_time=time[length(time)-1]\nprint end_time\n"
    for label,vector in zip((*CAPS,"L1","T1P","T1S1","T1S2","J2"),vectors):
        for how in ("avg","rms","min","max"):
            circuit+=f"meas tran {label}_{how} {how} {vector} from=700u to=800u\n"
    circuit+="set wr_singlescale\nset wr_vecnames\n"
    circuit+="setplot tran1\nset lin-tstart=700u\nset lin-tstop=800u\nset lin-tstep=10n\nlinearize "+" ".join(vectors[:5])+"\n"
    circuit+="wrdata capacitor_periods.dat "+" ".join(vectors[:5])+"\nquit\n.endc\n.end\n"
    (c/"case.cir").write_text(circuit,encoding="latin1")
    for name in (*re.findall(r'(?im)^\.include\s+"?([^"\s]+)',circuit),"spice.rc",".spiceinit"):
        shutil.copyfile(seed/name,c/name)
    result=subprocess.run([exe,"-b","-o","run.log","case.cir"],cwd=c,stdout=subprocess.DEVNULL)
    log=(c/"run.log").read_text(encoding="latin1")
    if result.returncode or "aborted" in log.lower():
        raise RuntimeError(f"{c}: {log[-750:]}")
    k={name.lower():float(value) for name,value in re.findall(r"(?mi)^([a-z0-9_]+)\s*=\s*([-+.\deE]+)",log)}
    assert abs(k["end_time"]-.0008)<1e-10
    wave=np.loadtxt(c/"capacitor_periods.dat",skiprows=1)
    keep=(wave[:,0]>=.0007-1e-12)&(wave[:,0]<.0008-1e-12);t=wave[keep,0]
    assert np.isclose(t[-1]-t[0],.0001,rtol=.002) and np.ptp(np.diff(t))<1e-12
    f=np.fft.rfftfreq(len(t),np.mean(np.diff(t)))
    rows=[];winds=[]
    for i,r in enumerate(CAPS):
        a=wave[keep,i+1];four=np.fft.rfft(a-a.mean())/len(t)
        def band(lo,hi):
            mask=(f>=lo-100)&(f<hi-100);return float(np.sqrt(2*np.sum(abs(four[mask])**2)))
        key=r.lower()
        dc=k[key+"_avg"];total=k[key+"_rms"];ac=np.sqrt(max(0,total**2-dc**2));rated=4.2 if i==0 else 5.4
        rows.append(dict(input_V=line,reference=r,part="25SVPG150M" if i==0 else "20SVPF560M",
                         full_RMS_A=total,AC_only_RMS_A=ac,Iavg_A=dc,
                         below_100kHz_Arms=band(1000,100e3),band_100_to_below_500kHz_Arms=band(100e3,500e3),
                         at_or_above_500kHz_Arms=band(500e3,1e11),rated_100kHz_105C_Arms=rated,
                         margin_to_reference_rating_A=rated-ac,percent_of_reference_rating=100*ac/rated,
                         input_board_sha256=m["board_sha256"],deck_sha256=hashlib.sha256((c/"case.cir").read_bytes()).hexdigest()))
    for key in ("L1","T1P","T1S1","T1S2"):
        a=key.lower();rms=k[a+"_rms"];dc=k[a+"_avg"];hi=k[a+"_max"];lo=k[a+"_min"]
        winds.append(dict(board_sha256=m["board_sha256"],input_V=line,winding=key,signed_average_A=dc,total_rms_A=rms,
                          AC_only_rms_A=np.sqrt(max(0,rms**2-dc**2)),peak_A=hi,valley_A=lo,
                          peak_to_peak_A=hi-lo,Kr_for_L1_only=(hi/(hi-lo) if key=="L1" else ""),
                          source="nominal 12 uH output choke, detailed switched full-load stage"))
    np.savez_compressed(c/"capacitor_periods.npz",t=t,currents=wave[keep,1:])
    (c/"capacitor_periods.dat").unlink()
    return rows,winds


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ngspice",required=True)
    ap.add_argument("--work",type=Path,help="native system work directory with cases/power/{40,50,60}")
    ap.add_argument("--matrix",type=Path,default=HERE/"output_bus_fine.json")
    ap.add_argument("--output",type=Path,default=HERE/"output_branch_fine_cases")
    ap.add_argument("--workers",type=int,default=2)
    args=ap.parse_args();exe=str(Path(shutil.which(args.ngspice) or args.ngspice).resolve())
    m=json.loads(args.matrix.read_text())
    source=args.work/"cases/power" if args.work else HERE/"output_branch_seeds"
    with ThreadPoolExecutor(args.workers) as pool:
        results=list(pool.map(run,[(v,(source/str(v)).resolve(),exe,args.output.resolve(),m) for v in (40,50,60)]))
    write(HERE/"output_capacitor_currents.csv",[row for rows,_ in results for row in rows])
    write(HERE/"winding_currents_detailed.csv",[row for _,rows in results for row in rows])
