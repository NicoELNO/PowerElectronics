"""Re-extract the four-layer input and bridge networks of one exact KiCad file."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
BRIDGE=HERE.parent/"bridge"
sys.path.insert(0,str(BRIDGE))
from bridge_projection import project


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--board",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--kicad-python",type=Path,required=True)
    p.add_argument("--reuse-input",action="store_true",help="Retain a complete input extraction for this exact file")
    p.add_argument("--reuse-bridge",action="store_true",help="Retain completed same-file bridge meshes")
    a=p.parse_args()
    out=a.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256(a.board.read_bytes()).hexdigest()
    single={**os.environ,"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"}
    flags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0)
    def run(*cmd):
        subprocess.run([sys.executable,*map(str,cmd)],check=True,env=single,creationflags=flags)
    destination=out/"routed.json"
    if not a.reuse_input:
        run(ROOT/"extraction_FW/run_extract.py",a.board.resolve(),out,"--kicad-python",a.kicad_python.resolve(),
            "--pitch",".28","--iterations","10")
    routed=json.loads(destination.read_text())
    if routed["board_sha256"]!=key:
        raise ValueError("Input extraction and board differ")
    comparisons=[]
    for kind,pitch,iters in (("dc_mesh",.28,0),("edge_mesh",.25,6)):
        stage=out/kind
        manifest=stage/"manifest.json"
        if not (a.reuse_bridge and manifest.is_file()):
            run(BRIDGE/"field_mesh.py",out/"native_copper.json.gz",stage,"--pitch",pitch,"--iterations",iters)
        metadata=json.loads(manifest.read_text())
        if (metadata["board_sha256"],metadata["pitch_mm"],metadata["energy_iterations"])!=(key,pitch,iters):
            raise ValueError(f"{kind} mesh does not match the requested artwork and solver")
        original="released_E_dc_mesh" if iters==0 else "released_E_edge_mesh"
        first="baseline_F_dc" if iters==0 else "baseline_F_edge"
        networks={"E":BRIDGE/original,"first F":BRIDGE/first,"initial Würth":BRIDGE/kind,"revised F":stage}
        results={label:project(folder) for label,folder in networks.items()}
        for label,values in results.items():
            fingerprint=json.loads((networks[label]/"manifest.json").read_text())["board_sha256"]
            for name,v in values.items():
                comparisons.append(dict(mesh=kind,revision=label,board_sha256=fingerprint,diagonal=name,
                    loop_L_nH=v["nH"],loop_hot_R_mohm=v["hot_mohm"]))
        if iters==0:
            def worst(label,field):
                return max(val[field] for val in results[label].values())
            routed["bridge_delta"]={"R_ohm":(worst("revised F","hot_mohm")-worst("E","hot_mohm"))*.001,
                "L_H":(worst("revised F","nH")-worst("E","nH"))*1e-9}
    destination.write_text(json.dumps(routed,indent=2))
    with (out/"bridge_comparison.csv").open("w",newline="",encoding="utf-8") as file:
        writer=csv.DictWriter(file,fieldnames=comparisons[0]);writer.writeheader();writer.writerows(comparisons)
    print(key,routed["bridge_delta"],flush=True)


if __name__=="__main__":
    main()
