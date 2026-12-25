"""Build a local, historical report with embedded summary tables only."""
import json, hashlib
import pandas as pd
from pathlib import Path
from .models import OUT

HERE=Path(__file__).parent
def build():
    def table(name):return pd.read_csv(OUT/(name+".csv"))
    def records(df):return json.loads(df.to_json(orient="records"))
    a=table("forecasts").merge(table("signals"),on=["book","season","model"],validate="1:1")
    hp=Path("work3/health.json")
    ap=Path("work4/pregame/availability.csv")
    if (hashlib.sha256(hp.read_bytes()).hexdigest()!="1a6ce7161895290f3081c60542a17b20105f009fff13b1b5282f5d28b1e726f1"
        or hashlib.sha256(ap.read_bytes()).hexdigest()!="fb65be8b2cf5f5ea22a003c7df709a6a723ffd41cac505488fb41b4c049d3657"):
        raise ValueError("Unrecognized historical evidence")
    h=json.loads(hp.read_text())
    n=pd.read_csv(ap).iloc[0]
    seconds=int(h["max_gap"])
    data=dict(availability=f"{n.eligible_for_full_state} eligible in prior {n.rows}-game replay",
              hours=f"{seconds//3600} h {seconds//60%60} min {seconds%60} s",
              coverageText=f"{h['unique_slots']:,} / {h['expected']:,} slots · {h['unique_slots']/h['expected']:.2%}",
              end=h['end'][:19],tail=records(table("upper_tail").query("model=='V4' and side=='all'")),
              models=json.loads((HERE/"registry.json").read_text())["models"],
              estimates=records(a),tiers=records(table("tiers")),stress=records(table("stress")),
              timing=records(table("timing").query("minimum==1")),coverage=records(table("december_coverage")))
    html=(HERE/"desk.html").read_text().replace("__DATA__",json.dumps(data,allow_nan=False).replace("<","\\u003c"))
    (OUT/"CBB-V5-Desk.html").write_text(html)
if __name__=="__main__":build()
