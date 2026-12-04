"""Measure fitted input-bank and primary-diode branches in the released ngspice stages."""
import argparse, csv, re, subprocess, zipfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('release_zip',type=Path);parser.add_argument('--out',type=Path,default=Path('stage_replays'));args=parser.parse_args()
 def run(line):
  folder=(args.out/str(line)).resolve();folder.mkdir(parents=True,exist_ok=True)
  prefix=f'results/native_cases/power/{line}/'
  with zipfile.ZipFile(args.release_zip) as z:
   for n in z.namelist():
    if n.startswith(prefix) and n.endswith(('.cir','.lib','.spiceinit','.rc')): (folder/Path(n).name).write_bytes(z.read(n))
  p=folder/'case.cir';s=p.read_text()
  # Every added voltage and current is an observation of an existing node or branch.
  save=['i(Lbulkesl)','i(Lc5)','i(Lc6)'];measure=[]
  for ref,branch in [('c1','Lbulkesl'),('c5','Lc5'),('c6','Lc6')]:
   measure += [f'meas tran qa_{ref}_rms rms i({branch}) from=700u to=800u']
  for num,end in enumerate(('a','ret','b','ret'),1):
   for name,i,an,cat in [('block',f'Lbs{num}',f'va{num}',end),('free',f'Lbyp{num}',f'by{num}',f'q{num}d')]:
    save+= [f'i({i})',f'v({an})',f'v({cat})']
    k=f'qa_{name}{num}';measure+= [f'let {k}_p=v({an},{cat})*i({i})',f'let {k}_r=v({cat},{an})',f'meas tran {k}_w avg {k}_p from=700u to=800u',f'meas tran {k}_v max {k}_r from=700u to=800u']
  s=s.replace('.control','.save '+' '.join(save)+'\n.control',1).replace('\nquit','\n'+'\n'.join(measure)+'\nquit',1)
  (folder/'case.cir').write_text(s)
  with (folder/'replay.log').open('w') as f:subprocess.run(['ngspice','-b','case.cir'],cwd=folder,stdout=f,stderr=subprocess.STDOUT,check=True)
  text=(folder/'replay.log').read_text();rows=dict((a,float(b)) for a,b in re.findall(r'^(qa_\w+)\s*=\s*([-+.\deE]+)',text,re.M))
  if len(rows)!=19:raise RuntimeError(f'{line} V failed: {len(rows)} of 19 measures')
  return dict(input_V=line,**rows)
 with ThreadPoolExecutor(max_workers=3) as pool:r=list(pool.map(run,[40,50,60]))
 with (args.out/'input_and_diode_results.csv').open('w') as f:
  w=csv.DictWriter(f,fieldnames=r[0]);w.writeheader();w.writerows(r)
if __name__=='__main__':main()
