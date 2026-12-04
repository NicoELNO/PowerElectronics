"""Physical differential input network and the sampled bridge's two input ports."""
from dataclasses import dataclass
import numpy as np
from scipy.linalg import expm


@dataclass
class Network:
    name: str
    guard_uH: float
    cable_uH: float
    cable_R: float
    l_scale: float
    c_scale: float
    esr_scale: float
    film_scale: float
    film_res: float
    lfil_res: float
    bypass_R: float | None = None
    bypass_nH: float | None = None


def networks(cl, p):
    models = []
    for f in cl.model_list():
        if "6.8uH_30uF" not in f.name:
            continue
        normal = f.name.startswith("final_")
        d = 0 if normal else (-1 if f.Escale <= 1 else 1)
        forms = [("_Llo", 1.275), ("_Lhi", 1.725)] + ([("_nom", 1.486)] if normal else [])
        for suffix, L in forms:
            models.append(Network(f.name+suffix, L, f.source_L, .020 if f.source_R==.030 else f.source_R,
                f.Lscale, f.Cscale, f.Escale, f.film_scale*f.Cscale,
                3*f.Rfilm+.015*(1+.01*d), f.R+p["filter_mohm"]*.001-.01452))
    from dataclasses import replace
    nominal=next(f for f in models if f.name.endswith("_nom"))
    for resistance,inductance in ((.003,5.),(.015,20.)):
        for L,suffix in ((1.275,"lo"),(1.725,"hi")):
            models.append(replace(nominal,name=f"bypass_{resistance:g}ohm_{inductance:g}nH_L{suffix}",
                                  guard_uH=L,bypass_R=resistance,bypass_nH=inductance))
    return models


def impedances(freq, v, f, p):
    s=2j*np.pi*freq
    g=p["guard_component"]; cap=p["capacitance_pf"]
    def c(a,b):
        return (cap.get(a+"--"+b,0)+cap.get(b+"--"+a,0))*1e-12
    def parallel(*zs):
        return 1/sum(1/z for z in zs)
    rw=g["R_winding_125C_mohm"]*.001
    winding=parallel(rw+s*f.guard_uH*1e-6,1/(s*9.173e-12),1082,
                     .028+s*p["catch_loop_nh"]*1e-9+1/(s*110e-12))
    jr=p["guard_mohm"]*.001-rw+s*p["connector_loop_nh"]*1e-9+winding
    rb=f.bypass_R if f.bypass_R is not None else p["bypass_mohm"]*.001
    lb=f.bypass_nH if f.bypass_nH is not None else p["bypass_loop_nh"]
    branch=parallel(10,rb+s*lb*1e-9)
    jb=p["film_pcb_matrix_nh"]
    ls=np.array(jb)+np.diag(p["film_component_esl_nh"])
    surf=np.asarray(p["film_trace_mohm"])*.001
    film=s[:,None,None]*ls[None,:,:]*1e-9+np.eye(3)[None,:,:]*(
        (f.film_res+surf)[None,None,:]+1/(s[:,None,None]*(10e-6*f.film_scale)))
    yfilm=np.linalg.solve(film,np.ones((len(s),3,1))).sum(axis=(1,2))
    lines=[(0,None,1/(f.cable_R+s*f.cable_uH*1e-6)),(0,1,1/jr+s*c("J1_PLUS","VIN_RAW")),
           (1,2,1/branch+s*(c("VIN_RAW","FILTER_PA")+c("VIN_RAW","VIN_FEED"))),
           (0,2,s*(c("J1_PLUS","FILTER_PA")+c("J1_PLUS","VIN_FEED"))),
           (0,3,s*c("J1_PLUS","VIN")),(1,3,s*c("VIN_RAW","VIN")),(2,None,yfilm),
           (2,3,1/(f.lfil_res+s*(6.8e-6*f.l_scale+p["filter_loop_nh"]*1e-9))
                 +s*(19.005324e-12+c("FILTER_PA","VIN")+c("VIN_FEED","VIN"))),
           (3,None,1/(.084*f.esr_scale+s*10e-9+1/(s*100e-6*f.c_scale))+
                   1/(.005*f.esr_scale+s*.5e-9+1/(s*2*{40:.54,50:.43,60:.35}[v]*1e-6*f.c_scale)))]
    y=np.zeros((len(freq),4,4),complex)
    for a,b,transfer in lines:
        y[:,a,a]+=transfer
        if b is not None:
            y[:,b,b]+=transfer;y[:,a,b]-=transfer;y[:,b,a]-=transfer
    i=np.zeros((len(freq),4,1));i[:,3,0]=1
    return np.linalg.solve(y,i)[:,3,0]


def passive_deck(v, f, p):
    g=p["guard_component"]; rw=g["R_winding_125C_mohm"]*.001
    rb=f.bypass_R if f.bypass_R is not None else p["bypass_mohm"]*.001
    lb=f.bypass_nH if f.bypass_nH is not None else p["bypass_loop_nh"]
    lines=[f"Rsource 0 src {f.cable_R}",f"Lsource src j1 {f.cable_uH}u",
           f"Raccess j1 ac {p['guard_mohm']*.001-rw:.15g}",f"Laccess ac pad {p['connector_loop_nh']}n",
           f"Rw pad wc {rw}",f"Lw wc raw {f.guard_uH}u","Cw pad raw 9.173p","Rcore pad raw 1082",
           f"Lcatch raw da {p['catch_loop_nh']}n","Res3d da db .028","Ces3d db pad 110p","Rpre raw pa 10",
           f"Rbyp raw bp {rb}",f"Lbyp bp pa {lb}n",
           f"Rlf pa lf {f.lfil_res}",f"Llf lf bus {6.8e-6*f.l_scale+p['filter_loop_nh']*1e-9:.15g}",
           "Clf pa bus 19.005324p",f"Rb bus rb {.084*f.esr_scale}","Lb rb cb 10n",f"Cb cb 0 {100*f.c_scale}u",
           f"Rc bus rc {.005*f.esr_scale}","Lc rc cc .5n",f"Cc cc 0 {2*{40:.54,50:.43,60:.35}[v]*f.c_scale}u"]
    ls=np.array(p["film_pcb_matrix_nh"])+np.diag(p["film_component_esl_nh"])
    for j in range(3):
        lines += [f"Lfilm{j} pa f{j}a {ls[j,j]}n",f"Rfilm{j} f{j}a f{j}b {f.film_res+p['film_trace_mohm'][j]*.001}",
                  f"Cfilm{j} f{j}b 0 {10*f.film_scale}u"]
        for k in range(j):
            lines += [f"Kfilm{k}{j} Lfilm{k} Lfilm{j} {ls[j,k]/(ls[j,j]*ls[k,k])**.5}"]
    ports={"J1_PLUS":"j1","VIN_RAW":"raw","VIN_FEED":"pa","FILTER_PA":"pa","VIN":"bus"}
    for j,(pair,cap) in enumerate(p["capacitance_pf"].items()):
        x,y=pair.split("--")
        if x in ports and y in ports and ports[x]!=ports[y] and cap>0:
            lines.append(f"Cpcb{j} {ports[x]} {ports[y]} {cap:.13g}p")
    return lines


def plant_states(args, mdl, cl):
    """Analytic saltation at the primary current comparator; same orbit for both control ports."""
    v,lo,lm,cs,es,_,ramp,amps,_,osc,drop,pd=args
    T=1/osc; slope=ramp*1e6*osc/200000; R=pd+.099+.025
    p=mdl.Plant([(150e-6*cs,.013*es),(2240e-6*cs,.003*es)],lo=lo*1e-6,lm=lm*1e-6,n=cl.NTR,load=12/amps)
    J,B,C,d,xe,_=mdl.plant(*args,True)
    h=p.h
    off=np.zeros((4,4));off[:3,:3]=p.A;off[0,0]-=.004/p.lo
    b=np.r_[p.n/p.lo,0,0,1/p.lm]; on=off-R*np.outer(b,h)
    f_on=on@xe+b*(v-drop+R*p.n*amps); fj=f_on-off@xe; den=h@f_on+slope
    aug=np.zeros((6,6));aug[:4,:4]=on;aug[:4,4]=b;aug[5,:4]=h
    E=expm(aug*d*T);M=E[:4,:4];U=E[:4,4];S=p.S@expm(off*(1-d)*T)
    Ix=E[5,:4]/T;Iv=E[5,4]/T;itrail=float(h@xe)
    # Returned observables are sampled output voltage and period-average port current.
    command=(J,B,S@(U-fj*(h@U)/den),C,Ix-itrail*(h@M)/(T*den),
             itrail/(T*den),Iv-itrail*(h@U)/(T*den))
    duty=(S@M,S@fj*T,S@U,C,Ix,itrail,Iv)
    return command,duty


def twoport(state, freq, osc):
    J,Bh,Bv,C,Ix,Ih,Iv=state
    z=np.exp(2j*np.pi*freq/osc)
    stack=np.broadcast_to(np.column_stack((Bh,Bv)),(len(freq),len(C),2))
    x=np.linalg.solve(z[:,None,None]*np.eye(len(C))-J,stack)
    gh=x[:,:,:1][:,:,0]@C; gv=x[:,:,1]@C
    ih=Ih+x[:,:,0]@Ix; iv=Iv+x[:,:,1]@Ix
    return 1/iv,1/(iv-ih*gv/gh)
