"""Extract the Layout FW input network from the four native filled copper layers."""
from pathlib import Path
import argparse
import collections
import csv
import gzip
import json
import math
import os
for variable in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[variable]='1'
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union, nearest_points
import sheet_model as mesh

p=argparse.ArgumentParser()
p.add_argument('geometry',type=Path)
p.add_argument('out',type=Path)
p.add_argument('--pitch',type=float,default=.32)
p.add_argument('--driver',action='store_true',help='Include auxiliary and local VDDP return coupling on the fully routed board')
p.add_argument('--iterations',type=int,default=5)
a=p.parse_args()
out=a.out
out.mkdir(parents=True,exist_ok=True)
with gzip.open(a.geometry,'rt',encoding='utf-8') as file:
    g=json.load(file)
pins=g['pin_nets']
def terminal(ref,net):
    matching=sorted(q for q,n in pins.items() if q.startswith(ref+'.') and n==net)
    if ref.startswith('QBP') and net in ('VIN_RAW','VIN_FEED','BPS'):
        assert matching
        return ref+('.S' if net=='BPS' else '.D')
    assert len(matching)==1,(ref,net,matching)
    return matching[0]
ports=collections.defaultdict(list)
records={}
def leg(id,net,start,end):
    s,e=terminal(start,net),terminal(end,net)
    ports[net].append((id,s,e))
    records[id]=(net,s,e)
leg('j_in','J1_PLUS','J1','LCON1')
leg('raw','VIN_RAW','LCON1','QBP1')
leg('ss','BPS','QBP1','QBP2')
leg('feed','VIN_FEED','QBP2','QB1')
leg('pa','FILTER_PA','QB1','LFIL1')
leg('bus','VIN','LFIL1','C1')
leg('return','AGND','C1','J1')
leg('sense_raw','VIN_RAW','RPRE1','QBP1')
leg('sense_feed','VIN_FEED','QBP2','RPRE1')
leg('catch_up','J1_PLUS','DCON1','LCON1')
leg('catch_down','VIN_RAW','LCON1','DCON1')
for i in range(1,4):
    cap='CFD'+str(i);r='RFD'+str(i)
    film=next(n for q,n in pins.items() if q.startswith(r+'.') and n!='FILTER_PA')
    leg('feed'+str(i),'FILTER_PA','LFIL1',r)
    leg('link'+str(i),film,r,cap)
    leg('return'+str(i),'AGND',cap,'C1')
# Two internal reference cuts partition the physical AGND current into local loops.
# They are numerical ports on existing AGND copper, not new board conductors.
agnd_plane=unary_union([Polygon(o,h).buffer(0) for n,z,(o,h) in g['copper'] if n=='AGND' and z==1])
extras=[]; cuts={}
for ref,near in [('RAW',terminal('LCON1','VIN_RAW')),('FEED',terminal('QB1','VIN_FEED'))]:
    rr=[Polygon(o,h) for q,z,xy,regions in g['pads'] if q==near for o,h in regions]
    xy=nearest_points(unary_union(rr).centroid,agnd_plane)[1]
    disk=xy.buffer(2).intersection(agnd_plane)
    if disk.geom_type=='MultiPolygon':disk=max(disk.geoms,key=lambda t:t.area)
    centre=disk.representative_point()
    extras.append(['CUT.'+ref,1,[centre.x,centre.y],[[list(disk.exterior.coords),[list(h.coords) for h in disk.interiors]]]])
    cuts[ref]=[centre.x,centre.y,disk.area]
def explicit(id,net,start,end):
    ports[net].append((id,start,end));records[id]=(net,start,end)
explicit('g_guard','AGND','CUT.RAW',terminal('J1','AGND'))
explicit('g_bypass','AGND','CUT.FEED','CUT.RAW')
explicit('g_filter','AGND',terminal('C1','AGND'),'CUT.FEED')
if a.driver:
    leg('aux_plus','AUX13','J7','CBL1')
    leg('aux_return','AGND','CBL1','J7')
    leg('driver_plus','BP5V','CBL2','UBD1')
    leg('driver_return','AGND','UBD1','CBL2')
mesh.PORTS=dict(ports)
mesh.keys=[row[0] for rows in ports.values() for row in rows]
model=mesh.Model(a.geometry,a.pitch,.75,extras)
def vec(seq):
    return np.array([seq.count(k)-seq.count('-'+k) for k in mesh.keys],dtype=float)
# J1 to local intermediate tap sections have no arbitrary remote earth path.
# The terminal convention below makes their series sum exactly the end-to-end loop.
groups={
    'connector':['j_in','g_guard'],
    'bypass':['raw','ss','feed','g_bypass'],
    'filter':['pa','bus','g_filter'],
    'full':['j_in','raw','ss','feed','pa','bus','return'],
    'bypass_at_resistor':['sense_raw','ss','sense_feed'],
    'catch':['catch_up','catch_down'],
    **{'film'+str(i):['feed'+str(i),'link'+str(i),'return'+str(i)] for i in range(1,4)}}
if a.driver:groups.update(aux_j7=['aux_plus','aux_return'],local_driver=['driver_plus','driver_return'])
names=list(groups)
v=np.vstack([vec(groups[n]) for n in names])
r=v@model.dcr@v.T
# Retain signed coupling and per-piece values. The minimisation allows induced sheet
# currents on the modelled nets. Ports remain fixed; no fictitious ground is present.
model.j=v@model.j
l,resid=model.calculate(a.iterations)
ix={n:i for i,n in enumerate(names)}
def val(mat,k):return float(mat[ix[k],ix[k]])
def write_csv(name,head,rows):
    with (out/name).open('w',newline='',encoding='utf-8') as f:
        writer=csv.writer(f);writer.writerow(head);writer.writerows(rows)
for data,labels,file in [(model.dcr,mesh.keys,'port_dc_mohm.csv'),(r,names,'loop_dc_mohm.csv'),(l,names,'loop_inductance_nh.csv')]:
    write_csv(file,['path',*labels],[[n,*row] for n,row in zip(labels,data)])
film=l[np.ix_([ix['film'+str(i)] for i in (1,2,3)],[ix['film'+str(i)] for i in (1,2,3)])]
off=film[np.triu_indices(3,k=1)]
common=float(np.clip(off.mean(),0,min(film.diagonal())*.99))
ind=(film.diagonal()-common).tolist()
# Allocate signed cross terms in proportion to linkage with the full supply current:
# each section gets Li = sum_j Mij; totals reproduce the complete native loop.
ids=[ix[k] for k in ('connector','bypass','filter')]
pieces=l[np.ix_(ids,ids)]
linkage=pieces.sum(axis=1)
# A passive representation uses nonnegative sections, scaled to the native full-loop result.
shares=np.maximum(linkage,0);shares*=val(l,'full')/sum(shares)
hot=1+.00393*(125-20)
wind=1+.00393*(125-25)
guard_winding_hot=1.44 * hot
rhot=lambda s:val(r,s)*hot
def route_hot(ids):
    v=vec(ids);return float(v@model.dcr@v)*hot
channels=4.60
joints=.10
result=dict(board_sha256=model.sha,pitch_mm=a.pitch,iterations=a.iterations,relative_residual=dict(zip(names,resid)),
    guard_winding_reference_C=20, filter_winding_reference_C=25,copper_reference_C=20,copper_design_C=125,channel_Tj_C=175,channel_Vgs_min_V=10,
    outer_inner_copper_um=[70,35,35,70],via_plating_um_assumed=25,solder_interface_mohm_assumed=joints,
    # Branch allocated from LCON1 downstream edge to QB1 input. Independent RPRE1-pad check below.
    bypass_mohm=route_hot(['raw','ss','feed'])+channels+4*joints,
    bypass_at_RPRE1_mohm=rhot('bypass_at_resistor')+channels+4*joints,
    guard_mohm=route_hot(['j_in'])+guard_winding_hot+2*joints,
    guard_component={'manufacturer':'Würth Elektronik','mpn':'74436410150','working_voltage_V':250,
                     'L_nominal_uH':1.5,'L_tolerance_pct':15,'SRF_typ_MHz':43.24,
                     'R_winding_max_20C_mohm':1.44,'R_winding_125C_mohm':guard_winding_hot,
                     'R_PCB_125C_mohm':route_hot(['j_in']),'R_joints_assumed_mohm':2*joints},
    filter_mohm=route_hot(['pa','bus','return'])+8.90*wind+2*joints,
    filter_positive_hot_mohm=route_hot(['pa','bus'])+8.90*wind+2*joints,ground_return_hot_mohm=route_hot(['return']),
    total_copper_hot_mohm=rhot('full'),dc_r20_by_block_mohm={k:val(r,k) for k in names},
    film_loop_nh=ind,film_component_esl_nh=[29.5]*3,wima_esl_nh_assumed=[28.5]*3,resistor_esl_nh_assumed=[1.0]*3,
    film_component_sensitivity_nh=[18,45],common_return_nh=common,film_pcb_matrix_nh=film.tolist(),
    max_common_reduction_error_nh=float(np.max(abs(off-common))),
    film_trace_mohm=[rhot('film'+str(i)) for i in (1,2,3)],
    connector_loop_nh=float(shares[0]),bypass_loop_nh=float(shares[1]),filter_loop_nh=float(shares[2]),
    supply_loop_nh=val(l,'full'),catch_loop_nh=val(l,'catch'),
    independent_block_partial_nh={k:val(l,k) for k in names},
    return_partition_locations_xy_area_mm=cuts,block_signed_linkage_nh=linkage.tolist(),sheet_stack_centres_mm=mesh.zpos.tolist())
if a.driver:
    result['aux_to_j1_mutual_nh']=float(l[ix['aux_j7'],ix['full']])
    result['driver_to_j1_mutual_nh']=float(l[ix['local_driver'],ix['full']])
    result['aux_to_j1_transfer_mohm']=float(r[ix['aux_j7'],ix['full']])*hot
    result['driver_to_j1_transfer_mohm']=float(r[ix['local_driver'],ix['full']])*hot
(out/'routed.json').write_text(json.dumps(result,indent=2),encoding='utf8')
# Dimension the actual native geometry. The straight span is a lower bound and is
# deliberately distinct from a distributed-pour path length.
poses=collections.defaultdict(list)
for key,z,xy,rr in [*g['pads'],*extras]:
    geom=unary_union([Polygon(o,h) for o,h in rr]);poses[key].append(geom)
    ref,pad=key.split('.')
    if ref.startswith('QBP') and pad.isdigit() and int(pad)>1:
        poses[ref+('.S' if int(pad)<=6 else '.D')].append(geom)
rows=[]
for k in mesh.keys:
    net,s,e=records[k]
    x,y=[unary_union(poses[q]).centroid for q in (s,e)]
    rows.append([k,net,s,e,round(x.x,3),round(x.y,3),round(y.x,3),round(y.y,3),round(x.distance(y),3),round(model.path_lengths[k],3),round(.2462857*model.path_lengths[k]/max(1e-12,float(model.dcr[mesh.keys.index(k),mesh.keys.index(k)])),3),round(float(model.dcr[mesh.keys.index(k),mesh.keys.index(k)]),5)])
write_csv('terminal_dimensions.csv',['id','net','from','to','x1_mm','y1_mm','x2_mm','y2_mm','straight_span_mm','copper_grid_shortest_path_mm','equivalent_70um_single_layer_width_mm','R20_mohm'],rows)
write_csv('native_segments.csv',['net','layer','start_x','start_y','end_x','end_y','width_mm','centreline_length_mm'],
    [[net,ly,*s,*e,w,length] for net,ly,s,e,w,length in g['segments'] if net in ports])
write_csv('native_vias_and_barrels.csv',['net','x_mm','y_mm','drill_mm','land_mm','from_layer_index','to_layer_index'],[row for row in g['vias'] if row[0] in ports])
print(json.dumps({k:result[k] for k in ('board_sha256','guard_mohm','bypass_mohm','filter_mohm','film_loop_nh','common_return_nh','supply_loop_nh','catch_loop_nh')},indent=2))
