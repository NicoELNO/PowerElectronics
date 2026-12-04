"""Plate capacitance from actual layer overlap, with intervening copper screens."""
import argparse,csv,gzip,json
from pathlib import Path
from collections import defaultdict
from itertools import combinations
from shapely import union_all
from shapely.geometry import Polygon,box
p=argparse.ArgumentParser()
p.add_argument('geometry',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
with gzip.open(a.geometry,'rt',encoding='utf8') as f:d=json.load(f)
a.out.mkdir(exist_ok=True,parents=True)
nets=['J1_PLUS','VIN_RAW','VIN_FEED','FILTER_PA','VIN','AUX13','BP5V','BPVH','BPVM','BPS','BPDRV']
for r in ('BPG1','BPG2','FILM1','FILM2','FILM3'):nets.append(r)
pool=defaultdict(list);whole=defaultdict(list)
focus=box(-100,-15,75,120)
for n,i,(o,h) in d['copper']:
    q=Polygon(o,h).buffer(0)
    if not q.intersects(focus):continue
    q=q.intersection(focus)
    whole[i].append(q)
    if n:pool[n,i].append(q)
copper={k:union_all(q) for k,q in pool.items()};layers=[union_all(whole[i]) for i in range(4)]
z=[0,.2125,1.2975,1.51];t=[.07,.035,.035,.07];eps=.0088541878*4.3
from shapely.geometry import GeometryCollection
empty=GeometryCollection()
out=[];totals={}
for n,m in combinations(nets,2):
    cap=0
    for i,j in combinations(range(4),2):
        for top,bot in ((n,m),(m,n)):
            pa,pb=copper.get((top,i),empty),copper.get((bot,j),empty)
            if not pa.intersects(pb):continue
            region=pa.intersection(pb)
            for k in range(i+1,j):region=region.difference(layers[k])
            area=region.area;gap=z[j]-z[i]-(t[j]+t[i])/2
            c=area*eps/gap;cap+=c
            if c>1e-6:out.append([top,i,bot,j,area,gap,c])
    totals[n+'--'+m]=cap
floating='LCON1_FLOATING_LAND'
land_layer=next(layer for net,layer in copper if net==floating)
land=copper[floating,land_layer]
assert not land.is_empty, 'Missing the mechanical solder land from native artwork'
land_caps={}
for (net,layer),region in copper.items():
    if layer == land_layer or net == floating or not region.intersects(land):continue
    face=land.intersection(region)
    low,high=sorted((land_layer,layer))
    for middle in range(low+1,high):face=face.difference(layers[middle])
    gap=z[high]-z[low]-(t[high]+t[low])/2
    if face.area>0:land_caps[net]=land_caps.get(net,0)+face.area*eps/gap
land_total=sum(land_caps.values())
indirect={}
if land_total:
    for n,m in combinations(nets,2):
        extra=land_caps.get(n,0)*land_caps.get(m,0)/land_total
        if extra:
            indirect[n+'--'+m]=extra
            totals[n+'--'+m]+=extra
with (a.out/'overlap_capacitance.csv').open('w',newline='') as f:
    w=csv.writer(f);w.writerow(['net_a','layer_a','net_b','layer_b','visible_overlap_mm2','copper_face_gap_mm','calculated_pF']);w.writerows(out)
data={'board_sha256':d['sha256'],'epsilon_r':4.3,'limits':'Facing copper only, with intervening metal screened. The floating support land is eliminated with a capacitance star reduction. Coplanar fringing, populated-package and connector coupling require separate sensitivity or measurement.','floating_land_terminal_capacitances_pF':land_caps,'floating_land_pairwise_contributions_pF':indirect,'capacitance_pf':totals}
(a.out/'overlap_capacitance.json').write_text(json.dumps(data,indent=2))
for k,v in totals.items():
    if v>=.2 and any(x in k.split('--') for x in ('J1_PLUS','FILTER_PA','VIN')):print(k,round(v,3))
