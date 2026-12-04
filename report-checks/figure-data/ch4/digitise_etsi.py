"""Extract the vector reference from ETSI EN 300 132-2 V2.8.1 (2024-10), p.19, Fig.4.
Use: python3 digitise_etsi.py en_30013202v020801p.pdf etsi_figure4.csv
"""
import sys,csv
import pymupdf
with pymupdf.open(sys.argv[1]) as doc:paths=doc[18].get_drawings()
red=[p for p in paths if p['color']==(1.,0.,0.)]
points=[]
for path in red:
    for typ,*xy in path['items']:
        if typ!='l':continue
        for pt in xy:
            if not (84.67<=pt.x<=511.65):continue
            val=(10**(-1+4*(pt.x-84.68)/(511.64-84.68)),50*(292.959-pt.y)/(292.959-96.399))
            if not points or abs(val[0]-points[-1][0])>1e-5 or abs(val[1]-points[-1][1])>1e-4:points.append(val)
with open(sys.argv[2],'w') as f:
    w=csv.writer(f);w.writerow(['width_ms','ratio']);w.writerows(points)
