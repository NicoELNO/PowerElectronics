"""Run both periodic AC sweeps in PLECS Standalone. Uses only Python's standard library."""
import argparse
import cmath
import csv
import hashlib
import json
import math
from pathlib import Path
import tempfile
import time
import uuid
import xmlrpc.client

ROOT = Path(__file__).resolve().parent
MODEL = "Layout_F_voltage_loop"
ANALYSIS = "Voltage loop comparison"
CASES = (
    ("plant", "Plant pickup", "Uncompensated plant"),
    ("fitted", "Command injection/Response", "Fitted Type II loop"),
)

def mean(t, values):
    return sum((b-a)*(x+y)/2 for a,b,x,y in zip(t,t[1:],values,values[1:]))/(t[-1]-t[0])

def save_case(folder, case, response):
    f = response["F"]
    h = [complex(x,y) for x,y in zip(response["Gr"][0],response["Gi"][0])]
    if len(f)!=len(h) or not all(math.isfinite(v.real) and math.isfinite(v.imag) and abs(v)>0 for v in h):
        raise ValueError(f"Invalid complex samples for {case}")
    samples = sorted(dict(zip(f,h)).items())
    if samples[0][0]>101 or samples[-1][0]<9900 or len(samples)<20:
        raise ValueError(f"Only {len(samples)} samples, from {samples[0][0]} to {samples[-1][0]} Hz")
    rows = []
    for hz, transfer in samples:
        phase = math.degrees(cmath.phase(transfer))
        if rows:
            while phase-rows[-1][-1]>180: phase -= 360
            while phase-rows[-1][-1]<-180: phase += 360
        rows.append((hz,transfer.real,transfer.imag,20*math.log10(abs(transfer)),phase))
    with (folder/(case+".csv")).open("w",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["frequency_Hz","real_V_per_V","imag_V_per_V","gain_dB","phase_deg"])
        writer.writerows(rows)
    brackets = [(a,b) for a,b in zip(rows,rows[1:]) if (a[3]>=0) != (b[3]>=0)]
    if len(brackets)!=1 or brackets[0][0][3]<brackets[0][1][3]:
        raise ValueError(f"{case} has {len(brackets)} unity crossings. Inspect the exported curve.")
    a,b=brackets[0]
    fraction=a[3]/(a[3]-b[3])
    fc=math.exp(math.log(a[0])+fraction*math.log(b[0]/a[0]))
    phase=a[4]+fraction*(b[4]-a[4])
    return {"frequency_Hz":fc, "phase_deg":phase, "loop_phase_margin_deg":180+phase if case=="fitted" else None,
            "bracket_Hz":[a[0],b[0]], "bracket_dB":[a[3],b[3]], "points":len(rows),
            "band_Hz":[rows[0][0],rows[-1][0]]}

def read_native_cursors(plecs, folder):
    # GetCursorData belongs to the PLECS Octave interface. A temporary PLECS
    # model executes the same .m script supplied for use inside the desktop app.
    outfile=(folder/"PLECS_cursor_crossovers.csv").as_posix().replace("'","''")
    commands=f"crossing_file='{outfile}';\n"+(ROOT/"read_native_crossovers.m").read_text(encoding="utf-8")
    native_name="Read_Bode_"+uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory() as tmp:
        filename=Path(tmp)/(native_name+".plecs")
        filename.write_text('Plecs {\nName "'+native_name+'"\nVersion "4.7"\nTimeSpan "0.001"\n'
            +'InitializationCommands '+json.dumps(commands)+'\nSchematic {\nComponent {\nType Constant\n'
            +'Name "Zero"\nPosition [50, 50]\nParameter {\nVariable "Value"\nValue "0"\n}\n}\n}\n}\n',
            encoding="utf-8")
        plecs.load(filename.as_posix())
        try: plecs.simulate(native_name,{"SolverOpts":{"OutputTimes":[0,.001]}})
        finally: plecs.close(native_name)

def run(endpoint):
    folder=ROOT/"results"
    folder.mkdir(exist_ok=True)
    model_file=ROOT/(MODEL+".plecs")
    summary={"model_sha256":hashlib.sha256(model_file.read_bytes()).hexdigest(),"Vin_V":50,"load_A":5,
             "system_period_s":10e-6,"injection_V_peak":0.002,"slow_trim_V":2.627016528795}
    scope=MODEL+"/Analyses/"+ANALYSIS
    with xmlrpc.client.ServerProxy(endpoint) as rpc:
        p=rpc.plecs
        p.load(model_file.as_posix())
        p.scope(scope,"ClearTraces")
        # Average ten full bridge periods at the end of the warm simulation.
        times=[.0119+i*1e-7 for i in range(1001)]
        warm=p.simulate(MODEL,{"SolverOpts":{"TimeSpan":.012,"OutputTimes":times}})
        t=warm["Time"]; volt,amps,returned,driven=warm["Values"]
        summary["bias"]={"J2_V":mean(t,volt),"L1_A":mean(t,amps),"returned_V":mean(t,returned),"driven_V":mean(t,driven)}
        if abs(summary["bias"]["J2_V"]-12)>.01 or abs(summary["bias"]["L1_A"]-5)>.01:
            raise RuntimeError(f"Unexpected operating point: {summary['bias']}")
        print("Warm operating point:",summary["bias"],flush=True)
        for key,response,label in CASES:
            start=time.monotonic()
            print("Starting",label,flush=True)
            data=p.analyze(MODEL,ANALYSIS,{"AnalysisOpts":{"Response":response,"ShowResults":1}})
            summary[key]=save_case(folder,key,data)
            name=p.scope(scope,"HoldTrace",label)
            if name!=label:
                raise RuntimeError(f"Expected trace {label}, received {name}")
            p.scope(scope,"SaveTraces",(folder/"Layout_F_Bode.trace").as_posix())
            print(key,summary[key],"elapsed seconds",round(time.monotonic()-start),flush=True)
            (folder/"measurements.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
        read_native_cursors(p,folder)
    return summary

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint",default="http://127.0.0.1:1080/RPC2")
    run(parser.parse_args().endpoint)
