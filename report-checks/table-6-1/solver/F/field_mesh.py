"""Four-layer finite-volume sheet currents and signed partial inductance of the fabricated artwork.
Run native_geometry.py with KiCad first. All lengths here are millimetres, L in nH and R in mΩ.
"""
from pathlib import Path
import argparse,collections,csv,gzip,json,hashlib,time
import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.affinity import scale
from shapely.ops import unary_union
from scipy import sparse
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu
from scipy.fft import rfft2,irfft2,next_fast_len
from ports import PORTS
import os

for i in range(1,5):
    d=['VIN','NODE_A','VIN','NODE_B'][i-1];s=['NODE_A','PGND_S','NODE_B','PGND_S'][i-1]
    PORTS[d].append((f'ZH{i}',f'Q{i}.2',f'RZ{i}.1'))
    PORTS[f'SN_Q{i}']=[(f'ZM{i}',f'RZ{i}.2',f'CZ{i}.1')]
    PORTS[s].append((f'ZL{i}',f'CZ{i}.2',f'DBLK{i}.2'))
keys=[p[0] for ports in PORTS.values() for p in ports]
zpos=np.array([0,.2125,1.2975,1.51]);thick=np.array([.07,.035,.035,.07])
class Model:
 def __init__(self,fn,h,contact):
    self.h=h
    with gzip.open(fn,'rt',encoding='utf8') as f:d=json.load(f)
    self.sha=d['sha256'];ge=collections.defaultdict(list);pa=collections.defaultdict(list);vi=collections.defaultdict(list)
    for n,z,(outer,holes) in d['copper']:
        if n in PORTS:ge[n,z].append(Polygon(outer,holes).buffer(0))
    for name,z,(x,y),rr in d['pads']:
        g=unary_union([Polygon(o,k).buffer(0) for o,k in rr]);p=(x,y,g,z);pa[name].append(p)
        ref,pin=name.split('.')
        if ref.startswith('DBLK') and pin in ('1','3') or ref.startswith('DFW') and pin in ('1','2'):pa[ref+'.A'].append(p)
    for n,x,y,dr,wd,zt,zb in d['vias']:vi[n].append((x,y,dr,wd,zt,zb))
    bounds=unary_union([unary_union(v) for v in ge.values()]).bounds
    # Use the released E lattice phase while allowing the F outline to extend left/up.
    # Translating the lattice independently would change the connectivity of thin traces.
    ox,oy=1.,-1.
    xv=ox+h*np.arange(np.floor((np.floor(bounds[0])-1-ox)/h),np.ceil((np.ceil(bounds[2])+1-ox)/h))
    yv=oy+h*np.arange(np.floor((np.floor(bounds[1])-1-oy)/h),np.ceil((np.ceil(bounds[3])+1-oy)/h))
    X,Y=np.meshgrid(xv,yv);ny,nx=X.shape;self.shape=(ny,nx);self.info=[];self.offset=[];base=0;col=0
    ids=[];lengths=[];trial=[];self.dcr=np.zeros((len(keys),len(keys)))
    for net,ports in PORTS.items():
        polys=[unary_union(ge.get((net,i),[])) for i in range(4)]
        mask=np.array([shapely.intersects_xy(g.buffer(.285*h),X,Y) for g in polys])
        node=np.full(mask.shape,-1,dtype=np.int32);ni=mask.sum();node[mask]=np.arange(ni);A=[];B=[];W=[];channels=[];pos=[];ls=[]
        def edge(a,b,w,chan,y,x,length):
            A.extend(np.atleast_1d(a));B.extend(np.atleast_1d(b));W.extend(np.atleast_1d(w));channels.extend(np.atleast_1d(chan));pos.extend(np.atleast_1d(y)*nx+np.atleast_1d(x));ls.extend(np.broadcast_to(length,np.atleast_1d(a).shape))
        for di,(dy,dx) in enumerate(((0,1),(1,0))):
            near=mask & np.roll(mask,(-dy,-dx),(1,2))
            if dx:near[:,:,-1]=False
            if dy:near[:,-1,:]=False
            z,y,x=np.nonzero(near);edge(node[z,y,x],node[z,y+dy,x+dx],thick[z]/.07,z+di*4,y,x,h)
        for x,y,dr,wd,zt,zb in vi[net]:
            iy,ix=round((y-yv[0])/h),round((x-xv[0])/h)
            for z in range(zt,zb):
                opts=[(np.hypot(xv[c]-x,yv[r]-y),r,c) for r in range(max(0,iy-2),min(ny,iy+3)) for c in range(max(0,ix-2),min(nx,ix+3)) if mask[z,r,c] and mask[z+1,r,c]]
                if not opts:continue
                dist,r,c=min(opts)
                if dist>wd/2+h*.52:continue
                dz=zpos[z+1]-zpos[z];edge(node[z,r,c],node[z+1,r,c],np.pi*dr*.025/(dz*.07),8+z,r,c,dz)
        a=np.array(A);b=np.array(B);w=np.array(W);gg=sparse.coo_matrix((np.ones(len(a)),(a,b)),shape=(ni,ni)).tocsr()
        _,groups=connected_components(gg,directed=False);cur=np.zeros((ni,len(ports)))
        for idx,(key,start,end) in enumerate(ports):
            for pin,sign in [(start,1),(end,-1)]:
                cells=[]
                for x,y,g,z in pa[pin]:
                    small=scale(g,xfact=contact,yfact=contact,origin=(x,y));idxs=np.nonzero(shapely.intersects_xy(small,X,Y)&mask[z])
                    cells.extend(node[z,idxs[0],idxs[1]])
                    if not len(idxs[0]):
                        r,c=round((y-yv[0])/h),round((x-xv[0])/h)
                        if mask[z,r,c]:cells.append(node[z,r,c])
                cells=np.unique(cells).astype(int);assert len(cells),(key,pin,'terminal off grid')
                cur[cells,idx]+=sign/len(cells)
            assert len(set(groups[np.nonzero(cur[:,idx])[0]]))==1,(net,key,start,end,'electrically disconnected at this mesh')
        ref=np.zeros(ni);ref[np.unique(groups,return_index=True)[1]]=1
        lap=sparse.coo_matrix((np.r_[w,w,-w,-w],(np.r_[a,b,a,b],np.r_[a,b,b,a])),shape=(ni,ni)).tocsc()+sparse.diags(ref)
        solver=splu(lap.tocsc());v=solver.solve(cur);j=w[:,None]*(v[a]-v[b]);ix=slice(col,col+len(ports))
        self.dcr[ix,ix]=(j.T/w)@j*.2462857
        trial.append((ix,j.T));self.info.append((slice(base,base+len(a)),a,b,w,ni,solver));base+=len(a);col+=len(ports)
        ids.extend(np.array(channels)*nx*ny+np.array(pos));lengths.extend(ls)
    self.j=np.zeros((len(keys),base))
    for (ix,v),(sl,*_) in zip(trial,self.info):self.j[ix,sl]=v
    self.ids=np.asarray(ids);self.le=np.asarray(lengths);self.nfft=(next_fast_len(2*ny),next_fast_len(2*nx))
    fy=np.fft.fftfreq(self.nfft[0])*self.nfft[0]*h;fx=np.fft.fftfreq(self.nfft[1])*self.nfft[1]*h;rr=np.hypot(fy[:,None],fx[None,:])
    self.ps={};self.vs={}
    for i in range(4):
        for k in range(i,4):
            d=np.hypot(rr,zpos[i]-zpos[k]);d[0,0]=h/2.97321 if i==k else abs(zpos[i]-zpos[k]);self.ps[i,k]=self.ps[k,i]=rfft2(.1/d)
    rr[0,0]=.15
    def F(a):return a*np.arcsinh(a/rr)-np.hypot(a,rr)
    for i in range(3):
        for k in range(i,3):
            a,b=zpos[i:i+2];c,d=zpos[k:k+2];self.vs[i,k]=self.vs[k,i]=rfft2(.1*(F(b-c)-F(a-c)-F(b-d)+F(a-d))/((b-a)*(d-c)))
 def induct(self,j):
    ny,nx=self.shape;f=np.bincount(self.ids,self.le*j,minlength=11*ny*nx).reshape(11,ny,nx)
    trans=rfft2(f,s=self.nfft);v=np.zeros_like(trans)
    for i in range(4):
        for k in range(4):
            ker=self.ps[i,k];v[i]+=ker*trans[k];v[4+i]+=ker*trans[4+k]
    for i in range(3):
        for k in range(3):v[8+i]+=self.vs[i,k]*trans[8+k]
    a=irfft2(v,s=self.nfft)[:,:ny,:nx].reshape(-1);return self.le*a[self.ids]
 def project(self,g):
    out=np.empty_like(g)
    for sl,a,b,w,ni,solver in self.info:
        t=w*g[sl];d=np.bincount(a,t,minlength=ni)-np.bincount(b,t,minlength=ni);v=solver.solve(d);out[sl]=t-w*(v[a]-v[b])
    return out
 def calculate(self,iters):
    currents=self.j.copy();res=[]
    for i,x in enumerate(currents):
        if not iters:res.append(None);continue
        a=self.induct(x);z=self.project(a);p=-z;rz=np.dot(a,z);initial=max(rz,1e-24);resid=1.
        for _ in range(iters):
            if rz<initial*.006**2:break
            ap=self.induct(p);pap=np.dot(p,ap)
            if pap<=0:break
            step=rz/pap;x+=step*p;a+=step*ap;z=self.project(a);nrz=max(0,np.dot(a,z));p=-z+(nrz/rz)*p;rz=nrz
        res.append(float(np.sqrt(rz/initial)))
        print(keys[i],round(res[-1],4),flush=True)
    v=np.array([self.induct(row) for row in currents]);m=currents@v.T;return (m+m.T)/2,res
def run():
 p=argparse.ArgumentParser();p.add_argument('geometry');p.add_argument('output');p.add_argument('--pitch',type=float,default=.28);p.add_argument('--iterations',type=int,default=0);args=p.parse_args()
 out=Path(args.output);out.mkdir(parents=True,exist_ok=True);t=time.time();model=Model(args.geometry,args.pitch,.75);print('mesh ready',model.j.shape,flush=True);L,res=model.calculate(args.iterations)
 for name,m in [('partial_nH',L),('dc_resistance_mohm',model.dcr)]:
    with (out/(name+'.csv')).open('w',newline='') as f:w=csv.writer(f);w.writerow(['port',*keys]);w.writerows([[k,*[f'{v:.9f}' for v in row]] for k,row in zip(keys,m)])
 def q(values,m):
    vec=np.array([values.get(k,0) for k in keys]);return float(vec@m@vec)
 loops={};resist={}
 for i,c,mid in [(1,5,'A'),(3,6,'B')]:
    path={f'V{i}':1,f'V{c}':-1,f'G{c}':1,f'X{i}':1,f'X{i+1}':1,f'S{i+1}':1,f'{mid}{i}':1,f'{mid}{i+1}':1}
    loops['C'+str(c)]=q(path,L);resist['C'+str(c)]=q(path,model.dcr)
 locals_={}
 for i in range(1,5):
    locals_[str(i)]={'blocker_copper_nH':q({f'X{i}':1},L),'freewheel_copper_nH':q({f'U{i}':1,f'Y{i}':1},L),'driver_output_and_return_nH':q({f'O{i}':1,f'E{i}':1,f'H{i}':1,f'X{i}':1},L),'snubber_copper_nH':q({f'ZH{i}':1,f'ZM{i}':1,f'ZL{i}':1},L)}
 (out/'manifest.json').write_text(json.dumps(dict(board_sha256=model.sha,pitch_mm=args.pitch,stack_centre_z_mm=zpos.tolist(),contact_fraction=.75,edge_count=model.j.shape[1],energy_iterations=args.iterations,relative_residual=res,loop_nH=loops,loop_mohm=resist,devices=locals_,min_eigen_nH=float(np.linalg.eigvalsh(L)[0]),seconds=time.time()-t),indent=2))
 print(loops,resist,flush=True)
if __name__=='__main__':
 run()
