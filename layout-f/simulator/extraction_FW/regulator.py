import argparse,csv,gzip,json
from pathlib import Path
from shapely import union_all
from shapely.geometry import Point,Polygon
p=argparse.ArgumentParser()
p.add_argument('geometry',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
with gzip.open(a.geometry,'rt',encoding='utf8') as f:d=json.load(f)
a.out.mkdir(parents=True,exist_ok=True)
tab=next(x for x in d['pads'] if x[0]=='UBL1.4')
centre=Point(tab[2]); data=[]
for radius in (5,10,15):
    disk=centre.buffer(radius,quad_segs=40)
    for i,layer in enumerate(('F.Cu','In1.Cu','In2.Cu','B.Cu')):
        polys=[Polygon(o,h).buffer(0) for n,z,(o,h) in d['copper'] if n=='AGND' and z==i]
        foil=union_all([x.intersection(disk) for x in polys if x.intersects(disk)])
        v=[x for n,x,y,dr,wd,z1,z2 in d['vias'] if n=='AGND' and z1<=i<=z2 and Point(x,y).within(disk)]
        data.append([radius,layer,round(foil.area,3),len(v)])
with (a.out/'regulator_local_foil.csv').open('w',newline='') as f:
    w=csv.writer(f);w.writerow(['radius_from_UBL1_tab_mm','layer','AGND_foil_within_disk_mm2','AGND_vias_and_plated_barrels_in_disk']);w.writerows(data)
ref=.040*(13.65-4.85);table=dict(board_sha256=d['sha256'],tab_xy_mm=list(centre.coords[0]),power_W_worst_input_low_5V_assumption=ref,
    J7_budget_mA=200,revision_allowance_mA=154,margin_mA=46,reference_board_theta_JA_K_W=64.2,
    delta_T_on_TI_reference_board_K=ref*64.2,maximum_theta_for_Tj125C_at_Ta50_K_W=(125-50)/ref,
    status='Copper-area and power budget check. Installed junction temperature and J7 rail startup require a prototype. Reference-board thermal resistance is not a prediction for this artwork.')
(a.out/'regulator_thermal.json').write_text(json.dumps(table,indent=2))
