"""Retained Group 15 Alpha N60-20B rail plate/fin model, 46 intact pins after machining. Geometry and boundaries unchanged from Layout E."""
import math
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve
# Read from Alpha's N60 curve (open triangle), ducted, 12.7 mm square heater.
# Source: https://www.alphanovatech.com/en/c_n60e.html
CURVE=[(.5,1.75),(.75,1.49),(1.,1.32),(1.5,1.12),(2.,1.00),(3.,.85),(4.,.74)]
PIN_FLAT=.0024
PIN_SIDE=PIN_FLAT/math.sqrt(3)
AREA=1.5*math.sqrt(3)*PIN_SIDE**2
PERIM=6*PIN_SIDE
HEIGHT=.016
class Plate:
    def __init__(self,cut,pitch=1.0,k=170):
        self.k=k
        xs=np.arange(-30+pitch/2,30,pitch);zs=np.arange(-30+pitch/2,2 if cut else 30,pitch)
        X,Z=np.meshgrid(xs,zs); n=X.size; ids=np.arange(n).reshape(X.shape)
        th=np.full(X.shape,.004)
        if cut:
            for x in (-22,-8,8,22):th[((X-x)**2+(Z+16.2)**2)<=1.25**2]=.0005
        pair1=np.r_[ids[:,:-1].ravel(),ids[:-1,:].ravel()]
        pair2=np.r_[ids[:,1:].ravel(),ids[1:,:].ravel()]
        t=th.ravel();conduct=k*2*t[pair1]*t[pair2]/(t[pair1]+t[pair2])
        self.K=sparse.coo_matrix((np.r_[conduct,conduct,-conduct,-conduct],(np.r_[pair1,pair2,pair1,pair2],np.r_[pair1,pair2,pair2,pair1])),shape=(n,n)).tocsr()
        density=np.zeros(X.shape)
        for i in range(13):
            z=-27.3+4.55*i
            if cut and z>2:continue
            for x in (np.arange(7)*9.1-27.3 if i%2==0 else np.arange(6)*9.1-22.75):
                # Assign each hexagonal foot to nearby cells, conserving its area.
                mask=(np.abs(Z-z)<=1.20)&(np.sqrt(3)*np.abs(X-x)+np.abs(Z-z)<=2.40)
                density[mask]+=1/mask.sum()
        self.npins=round(density.sum());assert self.npins==(46 if cut else 85)
        self.area=(pitch*.001)**2;self.src=[]
        if cut:
            for xc in (-22,-8,8,22):
                a=(abs(X-xc)<4)&(abs(Z+21)<4)&(th>.001)
                self.src.append(a.ravel()/a.sum())
        else:
            left=np.maximum(0,np.minimum(X+pitch/2,6.35)-np.maximum(X-pitch/2,-6.35))
            up=np.maximum(0,np.minimum(Z+pitch/2,6.35)-np.maximum(Z-pitch/2,-6.35))
            a=left*up;self.src=[a.ravel()/a.sum()]
        self.density=density.ravel()
    def solve(self,h,power):
        ml=math.sqrt(h*PERIM/(self.k*AREA))*(HEIGHT+AREA/PERIM)
        fin_eff=math.tanh(ml)/ml
        pin_area=fin_eff*(PERIM*HEIGHT+AREA)
        surface=self.area+self.density*(pin_area-AREA)
        temp=spsolve(self.K+sparse.diags(h*surface),(np.array(power)@np.array(self.src)))
        balance=np.sum(h*surface*temp)
        assert abs(balance-sum(power)) <1e-6
        return np.array([s@temp for s in self.src]),fin_eff

