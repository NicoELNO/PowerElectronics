"""Re-evaluate FW return ratios with optical incremental gain at the native DC bias."""
import argparse,csv,math,re,shutil,subprocess,sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
import numpy as np
import pymupdf
from scipy.optimize import brentq

HERE=Path(__file__).resolve().parent
SEEDS=HERE.parent/"compensation/seeds"
sys.path.insert(0,str(SEEDS.parent))
from study import metrics
from compare_to_datasheet import data_at,SHEET
BOARD="c641c32b68671b1446e3316c70263a86347bd5ae49520cbb8919dafe9c309da5"


@lru_cache(maxsize=1)
def source_curves():
    page=pymupdf.open(SHEET)[4]
    return page.get_drawings()


def gain_range(led):
    p=source_curves();d=.02
    return np.array([1+(np.log(data_at(led*np.exp(d),p[i],p[42]["rect"],True))-
                        np.log(data_at(led*np.exp(-d),p[i],p[42]["rect"],True)))/(2*d) for i in range(61,68)])


def write(path,rows):
    with path.open("w",encoding="utf-8",newline="") as file:
        wr=csv.DictWriter(file,fieldnames=rows[0]);wr.writeheader();wr.writerows(rows)


def native(args,family,v,mode,network,gain=1):
    R,C,collector,cf2=network;tag=f"{family}_{v}V_filtered_{mode}"
    path=args.work/f"R{R:g}_C{C:g}_pair{collector:g}_CF2{cf2:g}"/tag/f"g{gain:.7f}"
    path.mkdir(parents=True,exist_ok=True)
    circuit=(SEEDS/(tag+".cir")).read_text()
    for name,mult in (("Rlead",R/82.),("Cf1",C/8.2),("Rf4",collector/1000),
                      ("Rdown",collector/1000),("Cf2",cf2/470)):
        circuit,n=re.subn(rf"(?m)^({name}\s+\S+\s+\S+\s+)(\S+)",
                          lambda m:m[1]+f"{float(m[2])*mult:.13g}",circuit)
        assert n==1,name
    # High-pass feedforward has zero DC and unity AC gain over the sweep. It changes dIC/dIF only.
    orig=re.search(r"(?m)^Bopto0 opto0 0 V=([^\n]+)",circuit)
    assert orig
    circuit=circuit.replace(orig[0],f"Bopraw oraw 0 V={orig[1]}\nCac_only oraw gac 1\nRac_only gac 0 1G\nBopto0 opto0 0 V=V(oraw)+({gain:.12g}-1)*V(gac)")
    circuit=circuit.replace("\nop\n","\nop\nset numdgt=12\nlet actual_led=i(vledsense)\nlet actual_vce=v(vcommand)\nlet actual_tlk=v(fbk)\nprint actual_led actual_vce actual_tlk\n")
    circuit=re.sub(r"(?m)^wrdata .*", "wrdata response.dat -v(vcommand)/v(drive)",circuit)
    target=path/"case.cir"
    if not ((path/"response.dat").is_file() and target.is_file() and target.read_text()==circuit):
        target.write_text(circuit)
        for n in ("TL431_vendor.lib",".spiceinit","spice.rc"):shutil.copyfile(SEEDS/n,path/n)
        subprocess.run([args.ngspice,"-b","-o","run.log","case.cir"],cwd=path,check=True,stdout=subprocess.DEVNULL)
    log=(path/"run.log").read_text(encoding="latin1")
    op={k:float(v) for k,v in re.findall(r"(?m)^(actual_\w+)\s*=\s*([-+.\deE]+)",log)}
    response=np.loadtxt(path/"response.dat")
    return response[:,0],response[:,1]+1j*response[:,2],op,path


def exact_scaled(one,two,gain):
    # A single controlled source determines the command-return signal. Its surrounding network
    # is linearized about the same operating point. L(g) = A*g / (1+B*g).
    return 1/((2/one-2/two)/gain+(2/two-1/one))


def screen(args,tag):
    family,v,net=tag
    f,one,op,_=native(args,family,v,"fast",net)
    gains=gain_range(op["actual_led"]*1000)
    baseline=metrics(f,one);worst=metrics(f,one*max(gains))
    return dict(family=family,line_V=v,RF7_kohm=net[0],CF1_nF=net[1],RF4_RF5_ohm=net[2],CF2_pF=net[3],
                native_IF_mA=op["actual_led"]*1000,DC_VCE_V=op["actual_vce"],TL431_VKA_V=op["actual_tlk"],
                max_matched_slope=max(gains),baseline_Hz=baseline[0],baseline_PM_deg=baseline[1],
                max_slope_Hz=worst[0],max_slope_PM_deg=worst[1])


def evaluate(args,spec):
    family,v,net=spec
    f,fast1,op,_=native(args,family,v,"fast",net)
    _,fast2,op2,_=native(args,family,v,"fast",net,2)
    _,both1,_,_=native(args,family,v,"both",net)
    _,both2,_,_=native(args,family,v,"both",net,2)
    assert abs(op2["actual_led"]-op["actual_led"])<1e-10
    gain_curve=gain_range(op["actual_led"]*1000)
    gains=np.unique(np.r_[1.,gain_curve,np.linspace(gain_curve.min(),gain_curve.max(),81)])
    records=[]
    for g in gains:
        fast=exact_scaled(fast1,fast2,g);both=exact_scaled(both1,both2,g)
        fc,pm=metrics(f,fast);sf,sm=metrics(f,(both-fast)/(1+fast))
        records.append(dict(g=g,fc=fc,pm=pm,sfc=sf,spm=sm))
    matched=[r for r in records if r["g"]>=min(gain_curve)]
    worst=min(matched,key=lambda r:r["pm"]);slow=min(matched,key=lambda r:r["spm"]);normal=records[0]
    def p45(x):return metrics(f,exact_scaled(fast1,fast2,x))[1]-45
    threshold=brentq(p45,1,max(gain_curve)) if p45(1)*p45(max(gain_curve))<0 else ""
    seed=(SEEDS/f"{family}_{v}V_filtered_fast.cir").read_text()
    def resistance(part):return float(re.search(rf"(?m)^{part} \S+ \S+ (\S+)",seed)[1])
    pull=resistance("Rf4")*net[2]/1000;down=resistance("Rdown")*net[2]/1000
    c_bias=op["actual_vce"];iled=op["actual_led"]
    vled=2*(8.617333262e-5*300.15)*np.log1p(iled/1e-12)+2*iled
    ic=(5.1-c_bias)/pull-c_bias/down
    at25=next(row for row in records if row["g"]==gain_curve[3])
    result=dict(family=family,line_V=v,RF7_kohm=net[0],CF1_nF=net[1],RF4_RF5_ohm=net[2],CF2_pF=net[3],
                native_IF_mA=op["actual_led"]*1000,native_VCE_V=op["actual_vce"],native_TL431_VKA_V=op["actual_tlk"],
                gain_min_from_fig9=min(gain_curve),gain_max_from_fig9=max(gain_curve),baseline_fast_PM=normal["pm"],
                baseline_fast_Hz=normal["fc"],baseline_slow_PM=normal["spm"],matched_fast_min_PM=worst["pm"],
                limiting_fast_Hz=worst["fc"],limiting_fast_g=worst["g"],matched_fast_max_PM=max(r["pm"] for r in matched),
                matched_slow_min_PM=slow["spm"],limiting_slow_Hz=slow["sfc"],limiting_slow_g=slow["g"],
                collector_DC_mA=1000*ic,IF_bypass_mA=1000*vled/resistance("Rbias"),
                inferred_TL431_Ik_mA=1000*(iled+vled/resistance("Rbias")),primary_pullup_mA=1000*(5.1-c_bias)/pull,
                matched_25C_slope=at25["g"],matched_25C_PM=at25["pm"],matched_25C_Hz=at25["fc"],
                g_at_exact_45deg=threshold,board_sha256=BOARD)
    return result


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--ngspice",required=True)
    ap.add_argument("--work",required=True,type=Path);ap.add_argument("--workers",type=int,default=3)
    ap.add_argument("--mode",choices=("screen","study"),default="study")
    ap.add_argument("--networks",nargs="*",help="RF7-kohm,CF1-nF,RF4/RF5-ohm,CF2-pF")
    ap.add_argument("--output",type=Path)
    args=ap.parse_args();args.ngspice=str(Path(shutil.which(args.ngspice) or args.ngspice).resolve());args.work=args.work.resolve()
    if args.networks:
        nets=[tuple(map(float,s.split(","))) for s in args.networks]
    elif args.mode=="screen":
        nets=[(r,c,p,470) for r in (47.,62.,68.,82.) for c in (3.3,4.7,6.8,8.2) for p in (560,680,820)]
    else:nets=[(82.,8.2,1000,470),(68.,4.7,1000,470)]
    jobs=[(kind,v,n) for kind in ("minimum","nominal","light_typical","weak_rated","weak_light") for v in (40,50,60) for n in nets]
    if args.mode=="screen":jobs=[("minimum",40,n) for n in nets]+[("nominal",50,n) for n in nets]
    fun=screen if args.mode=="screen" else evaluate
    with ThreadPoolExecutor(args.workers) as pool:out=list(pool.map(lambda spec:fun(args,spec),jobs))
    write(args.output or HERE/("optical_slope_"+args.mode+".csv"),out)
