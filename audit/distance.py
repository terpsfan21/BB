"""Requirement 6 (historical part): does the signal still predict when graded at the opening line rather
than the close, and does the line move toward it?  Variant C's signal does not use the line, so the same
qualifying games are graded at both numbers.   Run: python3 audit/distance.py"""
import json
import sys

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, "audit"); sys.path.insert(0, "src")
from common import PRIV, record
import core

sc = pd.read_parquet(PRIV / "diagnosis_scored.parquet")
o = sc.dropna(subset=["open_margin"]).copy()
o["move"] = o.market_margin - o.open_margin                 # + = line moved toward the home side
o["clv"] = o.side * o.move                                   # + = moved toward the model's side
o["res_open"] = np.sign(o.side * (o.actual - o.open_margin))
o["open_err"] = o.actual - o.open_margin
R = {"coverage": {int(s): int(len(g)) for s, g in o.groupby("season")}, "groups": {}}
for name, part in (("2019-2021 (SBR opener)", o[o.season <= 2021]), ("2025 (partial, CBBD provider opener)", o[o.season == 2025]),
                   ("2026 (CBBD provider opener)", o[o.season == 2026]), ("all with an opener", o)):
    out = {}
    for lab, lo, hi in (("all eligible", 0, 9), ("0.5-1.0", 0.5, 1.0), ("1.0-1.5", 1.0, 1.5), ("1.5+", 1.5, 9), ("1.0+", 1.0, 9)):
        g = part[(part.signal.abs() >= lo) & (part.signal.abs() < hi)]
        if not len(g):
            continue
        ro, rc = record(g.res_open, g.date.values, n_boot=500), record(g.result, g.date.values, n_boot=500)
        out[lab] = {"n": int(len(g)), "open": ro, "close": rc, "mean_clv": float(g.clv.mean()),
                    "clv_se": float(g.clv.std() / np.sqrt(len(g))),
                    "moved_toward": float((g.clv > 0).mean()), "moved_away": float((g.clv < 0).mean()), "no_move": float((g.clv == 0).mean()),
                    "mean_abs_move": float(g.move.abs().mean())}
    sl_o, sl_c, sl_m = stats.linregress(part.signal, part.open_err), stats.linregress(part.signal, part.home_err), stats.linregress(part.signal, part.move)
    out["slopes"] = {"open_err_on_signal": [float(sl_o.slope), float(sl_o.stderr)], "close_err_on_signal": [float(sl_c.slope), float(sl_c.stderr)],
                     "move_on_signal": [float(sl_m.slope), float(sl_m.stderr)]}
    q = part[part.signal.abs() >= 1.0]
    # by how far the line moved: when the market moved against the model, does the model still win at the close?
    out["by_move"] = {lab: record(q[m].result, q[m].date.values, n_boot=300) for lab, m in
                      (("moved toward model 1+", q.clv >= 1), ("moved toward 0.5", (q.clv > 0) & (q.clv < 1)), ("no move", q.clv == 0),
                       ("moved against 0.5", (q.clv < 0) & (q.clv > -1)), ("moved against 1+", q.clv <= -1))}
    R["groups"][name] = out
json.dump(R, open(PRIV / "distance_results.json", "w"), indent=1, default=float)
f = lambda x: (x["wins"], x["losses"], x["pushes"], round(x["pct"], 1), round(x["roi"], 1)) if x.get("bets") else None
for k, v in R["groups"].items():
    print(k, v["slopes"])
    for lab, t in v.items():
        if lab in ("slopes", "by_move"): continue
        print("  ", lab, t["n"], "open", f(t["open"]), "close", f(t["close"]), "clv", round(t["mean_clv"], 3), "se", round(t["clv_se"], 3), "toward", round(t["moved_toward"], 3), "away", round(t["moved_away"], 3))
    print("   by move", {a: f(b) for a, b in v["by_move"].items()})
