"""Extract coupled VOUT and SGND access for the five capacitor branches from routed FW."""
import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np

HERE=Path(__file__).resolve().parent
EXTRACT=HERE.parents[1]/"extraction_FW"
sys.path.insert(0,str(EXTRACT))
import sheet_model as sheet

CAPS=("C3","C7","C8","C9","C10")


def extract(pitch,iterations,out,source=None):
    if source is None:source=EXTRACT/"results/native_copper.json.gz"
    with gzip.open(source,"rt",encoding="utf-8") as file:
        geometry=json.load(file)
    sheet.PORTS={
        "VOUT":[("feed_"+r,"L1.2",r+".1") for r in CAPS],
        "SGND":[("return_"+r,r+".2","T1.4") for r in CAPS],
    }
    sheet.keys=[k for ports in sheet.PORTS.values() for k,_,_ in ports]
    model=sheet.Model(source,pitch,.65)
    left=np.concatenate((np.eye(5),np.eye(5)),axis=1)
    lmat,resid=model.calculate(iterations)
    resistance=left@model.dcr@left.T
    inductance=left@lmat@left.T
    assert min(np.linalg.eigvalsh(resistance))>0 and min(np.linalg.eigvalsh(inductance))>0
    def coords(ref):
        return np.array([xy for name,_,xy,_ in geometry["pads"] if name==ref])
    terminals={"L1":coords("L1.2"),"T1":coords("T1.4")}
    rows=[]
    for r in CAPS:
        cp,cg=coords(r+".1"),coords(r+".2")
        f=float(np.linalg.norm(terminals["L1"]-cp[0],axis=1).min())
        g=float(np.linalg.norm(terminals["T1"]-cg[0],axis=1).min())
        rows.append(dict(board_sha256=model.sha,reference=r,VOUT_to_nearest_L1_2_pad_center_mm=f,SGND_to_nearest_T1_CT_center_mm=g,
                         prospective_pad_center_roundtrip_mm=f+g,grid_feed_representative_contact_mm=model.path_lengths["feed_"+r],
                         grid_return_representative_contact_mm=model.path_lengths["return_"+r],
                         grid_representative_roundtrip_mm=model.path_lengths["feed_"+r]+model.path_lengths["return_"+r]))
    with (out.with_suffix(".csv")).open("w",encoding="utf-8",newline="") as file:
        cw=csv.DictWriter(file,fieldnames=rows[0]);cw.writeheader();cw.writerows(rows)
    out.write_text(json.dumps(dict(board_sha256=model.sha,reference_order=CAPS,mesh_pitch_mm=pitch,contact_fraction=.65,
                                   iterations=iterations,residuals=resid,R20_mohm=resistance.tolist(),
                                   L_nH=inductance.tolist(),pad_distance_rows=rows),indent=2),encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pitch",type=float,default=.65)
    parser.add_argument("--iterations",type=int,default=5)
    parser.add_argument("--output",type=Path,default=HERE/"output_bus_matrix.json")
    args=parser.parse_args();extract(args.pitch,args.iterations,args.output)
