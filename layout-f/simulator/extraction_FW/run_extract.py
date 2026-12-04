"""Run native geometry serialization, input extraction and coupling for a released board."""
from pathlib import Path
import argparse,sys,subprocess,gzip,json,os
root=Path(__file__).resolve().parent
def run():
    p=argparse.ArgumentParser()
    p.add_argument('board',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--kicad-python',default=os.getenv('KICAD_PYTHON','python'))
    p.add_argument('--pitch',type=float,default=.28);p.add_argument('--iterations',type=int,default=10)
    p.add_argument('--omit-driver',action='store_true');p.add_argument('--skip-geometry',action='store_true')
    a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
    geo=out/'native_copper.json.gz'
    if not a.skip_geometry:subprocess.run([a.kicad_python,str(root/'native_geometry.py'),str(a.board.resolve()),str(geo)],check=True)
    subprocess.run([sys.executable,str(root/'extract_input.py'),str(geo),str(out),'--pitch',str(a.pitch),'--iterations',str(a.iterations),*([] if a.omit_driver else ['--driver'])],check=True)
    subprocess.run([sys.executable,str(root/'overlap.py'),str(geo),str(out)],check=True)
    subprocess.run([sys.executable,str(root/'regulator.py'),str(geo),str(out)],check=True)
    d=json.loads((out/'routed.json').read_bytes());c=json.loads((out/'overlap_capacitance.json').read_bytes())
    assert d['board_sha256']==c['board_sha256']
    d['capacitance_pf']=c['capacitance_pf']
    if not a.omit_driver:d['j7_mutual_nh']=d['aux_to_j1_mutual_nh']
    (out/'routed.json').write_text(json.dumps(d,indent=2),encoding='utf8')
if __name__=='__main__':run()
