"""Run with python -m research_v2.ops. No automatic scheduling or transmission."""
import argparse
import json
from pathlib import Path
import pandas as pd
from .inputs import assemble, utc
from .journal import DEFAULT_MODEL, database, freeze, run, verify
from .policy import evaluate
from .monitor import release, health


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=["freeze","score","health","release","replay"])
    p.add_argument("--root",type=Path,default=Path("data"))
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    p.add_argument("--db",type=Path,default=Path("data/raw/research_v2/locked.sqlite"))
    p.add_argument("--asof",help="Pre-holdout replay only, including timezone")
    a = p.parse_args()
    if a.command=="replay":
        if not a.asof:
            p.error("Supply --asof to replay")
        now = utc(a.asof)
        if now>=pd.Timestamp("2026-12-24T05:00:00Z"):
            p.error("Retrospective replay restricted to dates through December 23, 2026 ET")
        games,x,audit = assemble(a.root,now)
        receipt = utc(audit["request_minute"])+pd.Timedelta(minutes=5)
        if receipt>now or receipt>=utc(audit["deadline_utc"]):
            raise ValueError("Retrospective ratings unavailable by this time")
        model = json.loads(a.model.read_text())
        output = {"cohort":"REPLAY_ONLY_ASSUMED_RATING_LAG","audit":audit,
                  "rows":evaluate(games,x,model,now,receipt)}
    else:
        if a.asof:
            p.error("Cannot override the live clock")
        c = database(a.db)
        try:
            if a.command=="freeze":
                output = freeze(c,a.root,a.model)
            elif a.command=="score":
                output = run(c,a.root,a.model)
            else:
                verify(c,a.root,a.model)
                output = health(c) if a.command=="health" else release(c,a.root)
        finally:
            c.close()
    print(json.dumps(output,indent=2,allow_nan=False))


if __name__=="__main__":
    main()

