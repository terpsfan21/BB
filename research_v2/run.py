"""Rebuild the pinned development snapshot. No production or forward-log writes."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys
import pandas as pd
import numpy as np
from threadpoolctl import threadpool_limits
from .history import ROOT,backtest
from .uncertainty import uncertainty
from .forward import audit_live,replay
from .evaluate import assess
from .lab import run_lab,bh
from .timing import evaluate_timing
from .challenge import challenge,pbp

HERE=Path(__file__).resolve().parent
FORWARD=ROOT/"data/forward"


def verify_inputs():
    fingerprints=json.loads((HERE/"inputs.json").read_text())
    for file,expected in fingerprints.items():
        if hashlib.sha256((ROOT/file).read_bytes()).hexdigest()!=expected:
            raise ValueError(f"{file} changed. Rebuild from the pinned research branch in a separate checkout.")


def registry(folder):
    records=[]
    for name,key,metric,base in [
        ("architectures","model","MSE","raw close"),("ablation","block","MSE","with versus without block"),
        ("followup","test","mixed","with versus without block"),("pbp","feature","MSE","without PBP"),
        ("timing","model","MAE","entry quote")]:
        d=pd.read_csv(folder/(name+".csv"))
        for _,r in d.iterrows():
            records.append(dict(family=name,experiment=r[key],benchmark=r.get("baseline",base),
                unit=r.get("loss",metric),n=r.n,improvement=r.gain,ci_low=r.lo,ci_high=r.hi,
                p=r.p,q_family=r.bh_q))
    reg=pd.DataFrame(records)
    reg["q_joint"]=bh(reg.p)
    reg.to_csv(folder/"registry.csv",index=False)


def run(out,full=True):
    verify_inputs()
    out=Path(out).resolve()
    if any(p==out or p in out.parents for p in (ROOT/"data",ROOT/"frozen",HERE)):
        raise ValueError("Select a separate working directory outside data, frozen, and research_v2")
    out.mkdir(exist_ok=True,parents=True)
    with threadpool_limits(limits=1):
        print("Reproducing v1 and fitting the two v2 heads",flush=True)
        d,m,cv,report=backtest()
        m["uncertainty"]=uncertainty(d,m)
        (out/"model.json").write_text(json.dumps(m,indent=2,allow_nan=False))
        cv.to_csv(out/"choices.csv",index=False)
        l,am,p=audit_live(FORWARD)
        r,checks=replay(FORWARD,am,p,m)
        (out/"checks.json").write_text(json.dumps({**report,**checks},indent=2))
        for name,obj in (("ans",d),("live",l),("replay",r)):
            obj.to_parquet(out/(name+".parquet"),index=False)
        print("Grading forecasts and running execution diagnostics",flush=True)
        assess(d,l,r,out)
        evaluate_timing(FORWARD,out)
        challenge(out)
        pbp(out)
        if full:
            run_lab(out)
            registry(out)
    subprocess.run([sys.executable,"-m","research_v2.market.stress","--work",str(out),
                    "--data",str(ROOT/"data"),"--out",str(out/"market")],check=True,cwd=ROOT)
    print("Research tables saved in",out,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=ROOT/"work"/"replication")
    parser.add_argument("--core",action="store_true",help="Skip architecture and context sweep")
    args=parser.parse_args()
    run(args.out,not args.core)

