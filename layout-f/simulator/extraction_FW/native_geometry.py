"""Serialize KiCad's actual filled copper and numbered terminal regions for the field mesh."""
from pathlib import Path
import sys, json, gzip, hashlib
import pcbnew as pcb
board_path=Path(sys.argv[1]); destination=Path(sys.argv[2])
b=pcb.LoadBoard(str(board_path)); layers=[pcb.F_Cu,pcb.In1_Cu,pcb.In2_Cu,pcb.B_Cu]
def xy(p):return [pcb.ToMM(p.x),pcb.ToMM(p.y)]
def rings(poly):
 def vertices(c):return [xy(c.CPoint(i)) for i in range(c.PointCount())]
 return [[vertices(poly.COutline(i)),[vertices(poly.CHole(i,j)) for j in range(poly.HoleCount(i))]] for i in range(poly.OutlineCount()) if poly.COutline(i).PointCount()>=3]
g=[];pads=[];vias=[];pin_nets={};schedule=[];areas=[]
for z in b.Zones():
 if z.GetIsRuleArea():continue
 for i,ly in enumerate(layers):
  if z.IsOnLayer(ly):g.extend([[z.GetNetname(),i,r] for r in rings(z.GetFilledPolysList(ly))])
for f in b.GetFootprints():
 for p in f.Pads():
  n=p.GetNetname()
  # The WE-HCF's third solder land is mechanically required and electrically
  # floating. Keep its metal for electrostatics without inventing a circuit pin.
  if f.GetReference()=='LCON1' and not p.GetNumber() and p.IsOnLayer(f.GetLayer()):
   assert not n
   for r in rings(p.GetEffectivePolygon(f.GetLayer())):g.append(['LCON1_FLOATING_LAND',layers.index(f.GetLayer()),r])
   continue
  if not n or not p.GetNumber():continue
  pin_nets[f.GetReference()+'.'+p.GetNumber()]=n
  for i,l in enumerate(layers):
   if p.IsOnLayer(l):
    rr=rings(p.GetEffectivePolygon(l));g.extend([[n,i,r] for r in rr])
    if f.GetLayer()==l or p.GetAttribute()==pcb.PAD_ATTRIB_PTH and i==0:pads.append([f.GetReference()+'.'+p.GetNumber(),i,xy(p.GetPosition()),rr])
  if p.GetAttribute()==pcb.PAD_ATTRIB_PTH:vias.append([n,*xy(p.GetPosition()),min(xy(p.GetDrillSize())),min(xy(p.GetSize())),0,3])
for t in b.GetTracks():
 if not isinstance(t,pcb.PCB_VIA):schedule.append([t.GetNetname(),b.GetLayerName(t.GetLayer()),xy(t.GetStart()),xy(t.GetEnd()),pcb.ToMM(t.GetWidth()),pcb.ToMM(t.GetLength())])
 for i,l in enumerate(layers):
  if not t.IsOnLayer(l):continue
  p=pcb.SHAPE_POLY_SET();t.TransformShapeToPolygon(p,l,0,pcb.FromMM(.01),pcb.ERROR_INSIDE)
  g.extend([[t.GetNetname(),i,r] for r in rings(p)])
 if isinstance(t,pcb.PCB_VIA):
  span=[i for i,l in enumerate(layers) if t.IsOnLayer(l)]
  vias.append([t.GetNetname(),*xy(t.GetPosition()),pcb.ToMM(t.GetDrillValue()),pcb.ToMM(t.GetWidth(layers[span[0]])),min(span),max(span)])
out={'sha256':hashlib.sha256(board_path.read_bytes()).hexdigest(),'copper':g,'pads':pads,'vias':vias,'pin_nets':pin_nets,'segments':schedule}
with gzip.open(destination,'wt',encoding='utf8') as f:json.dump(out,f,separators=(',',':'))
