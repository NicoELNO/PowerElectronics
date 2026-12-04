"""Re-evaluate the physical 68 kΩ / 4.7 nF Type II on all routed sampled-plant corners."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import zipfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SIM=ROOT/"simulation_FW"

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--ngspice",required=True);p.add_argument("--work",required=True,type=Path)
    a=p.parse_args();work=a.work.resolve();base=work/"inputs";out=HERE/"corner_results"
    if work==ROOT or ROOT in work.parents:raise ValueError("A separate scratch directory is required.")
    base.mkdir(exist_ok=True,parents=True)
    with zipfile.ZipFile(SIM/"source/reference_models.zip") as z:z.extractall(base)
    (base/".complete").touch()
    ctl=base/"layout_e_input_filter_study/control"
    bundle=ctl/"release_loop_sources.zip";replacement=bundle.with_suffix(".candidate")
    edits=0
    with zipfile.ZipFile(bundle) as src,zipfile.ZipFile(replacement,"w",compression=zipfile.ZIP_DEFLATED) as dest:
        for item in src.infolist():
            buf=src.read(item)
            if item.filename.endswith("/servo_ac.py"):
                old=b"82000,8.2,b,ctr,pole";assert buf.count(old)==1
                buf=buf.replace(old,b"68000,4.7,b,ctr,pole");edits+=1
            dest.writestr(item,buf)
    assert edits==1;replacement.replace(bundle)
    case=ctl/"coupled_loop.py";s=case.read_text()
    archived="assert abs(pm0-float(case['fast_phase_deg']))<.02,(index,pm0,case['fast_phase_deg'])"
    assert s.count(archived)==1
    # The original self-test compares to the released RF7/CF1. The release's
    # main replay runs that test unmodified; these two values have changed.
    case.write_text(s.replace(archived,"assert np.isfinite(pm0), (index, pm0)"))
    env={**os.environ,"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"}
    subprocess.run([sys.executable,str(SIM/"studies.py"),"control","--work",str(work),"--out",str(out),"--ngspice",str(Path(a.ngspice).resolve()),"--workers","1"],check=True,env=env)
    def read(path):
        with path.open(encoding="utf-8-sig") as file:return list(csv.DictReader(file))
    rows=read(out/"protected_corners.csv");reference=read(SIM/"results/protected_corners.csv")
    def key(r):return r["name"],r["case_index"],r["vin"]
    assert len(rows)==len(reference)==19926 and set(map(key,rows))==set(map(key,reference))
    result=[]
    for line in (40,50,60):
        group=[r for r in rows if int(float(r["vin"]))==line]
        for mod,phase,cross in (("fast Type II","fast_PM_deg","fc_Hz"),("precision with fast loop closed","slow_PM_deg","slow_fc_Hz")):
            w=min(group,key=lambda r:float(r[phase]))
            result.append(dict(line_V=line,loop=mod,RF7_kohm=68,CF1_nF=4.7,cases=len(group),min_PM_deg=float(w[phase]),crossover_Hz=float(w[cross]),load_A=w["load"],oscillator_Hz=w["osc"],source_corner=w["name"],plant_corner=w["case_index"]))
    with (HERE/"candidate_worst.csv").open("w",newline="",encoding="utf-8-sig") as file:
        writer=csv.DictWriter(file,result[0]);writer.writeheader();writer.writerows(result)
    print(result,flush=True)

if __name__=="__main__":main()
