"""Part 3: original (published) vs reproduced original vs corrected matching, all nine combinations."""
import json

import numpy as np
import pandas as pd

from common import PRIV, ORIG_SPREADS
import core

CUTS = (0.5, 1.0, 1.5)
BANDS = ((0.5, 1.0), (1.0, 1.5), (1.5, 99))
out = {}


def run(tag, path, restrict=None, train_path=None):
    a, fa, c, fc = core.frames(path)
    if restrict is not None:
        a, c = a[a.muid.add(a.season.astype(str)).isin(restrict)], c[c.muid.add(c.season.astype(str)).isin(restrict)]
    ta = tc = None
    if train_path is not None:
        ta, _, tc, _ = core.frames(train_path)
    sc = {"A": core.graded(core.walk(a, fa, "home_err", train_frame=ta), "A"),
          "B": core.graded(core.walk(a, fa, "fav_err", train_frame=ta), "B"),
          "C": core.graded(core.walk(c, fc, "home_err", train_frame=tc), "C")}
    res = {}
    for v, s in sc.items():
        s.drop(columns=[x for x in s.columns if x.startswith("t1_s_") or x.startswith("t2_s_")], errors="ignore").to_parquet(PRIV / f"scored_{tag}_{v}.parquet", index=False)
        res[v] = {"eligible": len(s), "sd": float(s.signal.std()),
                  "cuts": {str(k): core.rec(s[s.signal.abs() >= k]) for k in CUTS}}
    s = sc["C"]
    res["C"]["bands"] = {f"{lo}-{hi}": core.rec(s[(s.signal.abs() >= lo) & (s.signal.abs() < hi)]) for lo, hi in BANDS}
    res["C"]["seasons"] = {str(k): {int(y): dict(core.rec(p[p.signal.abs() >= k]), eligible=int(len(p))) for y, p in s.groupby("season")} for k in CUTS}
    res["C"]["season_bands"] = {f"{lo}-{hi}": {int(y): core.rec(p[(p.signal.abs() >= lo) & (p.signal.abs() < hi)]) for y, p in s.groupby("season")} for lo, hi in BANDS}
    out[tag] = res
    r = res["C"]["cuts"]["1.0"]
    print(f"{tag}: C eligible {len(s):,}; 1.0+ {r['wins']}-{r['losses']}-{r['pushes']} {r['pct']:.2f}% roi {r['roi']:+.2f}% [{r['lo']:.1f},{r['hi']:.1f}]")
    return sc


o = run("orig", ORIG_SPREADS)
keys = set(pd.read_parquet(ORIG_SPREADS).dropna(subset=["market_margin"]).pipe(lambda d: d.muid + d.season.astype(str)))
run("corr_origgames", core.CORR_SPREADS, restrict=keys)          # corrected lines, original coverage only
run("corr_origmodel", core.CORR_SPREADS, train_path=ORIG_SPREADS)  # corrected games scored by models trained on the original table
n = run("corr", core.CORR_SPREADS)
json.dump(out, open(PRIV / "backtest_results.json", "w"), default=float)

# ---- decomposition on variant C at 1.0+
oc, nm, nc = o["C"], pd.read_parquet(PRIV / "scored_corr_origmodel_C.parquet"), n["C"]
k = ["season", "muid"]
m = oc[k + ["signal", "side", "result", "market_margin"]].merge(nc[k + ["signal", "side", "result", "market_margin"]], on=k, how="outer", suffixes=("_o", "_n"), indicator=True)
m = m.merge(nm[k + ["signal"]].rename(columns={"signal": "signal_om"}), on=k, how="left")
q_o, q_n = m.signal_o.abs() >= 1, m.signal_n.abs() >= 1
both = m._merge == "both"
wl = lambda r: f"{int((r > 0).sum())}-{int((r < 0).sum())}-{int((r == 0).sum())}"
dec = {
    "eligible_original": int((m._merge != "right_only").sum()), "eligible_corrected": int((m._merge != "left_only").sum()),
    "eligible_common": int(both.sum()), "eligible_removed": int((m._merge == "left_only").sum()), "eligible_added": int((m._merge == "right_only").sum()),
    "common_line_changed": int((both & (m.market_margin_o != m.market_margin_n)).sum()),
    "common_line_sign_flipped": int((both & (np.sign(m.market_margin_o) * np.sign(m.market_margin_n) < 0)).sum()),
    "qual_removed_games": wl(m.result_o[(m._merge == "left_only") & q_o]),
    "qual_added_games": wl(m.result_n[(m._merge == "right_only") & q_n]),
    "common_qual_both_same_side": wl(m.result_n[both & q_o & q_n & (m.side_o == m.side_n)]),
    "common_qual_both_same_side_original_result": wl(m.result_o[both & q_o & q_n & (m.side_o == m.side_n)]),
    "common_qual_both_switched_side": int((both & q_o & q_n & (m.side_o != m.side_n)).sum()),
    "common_left_threshold": wl(m.result_o[both & q_o & ~q_n]),
    "common_entered_threshold": wl(m.result_n[both & ~q_o & q_n]),
    "common_signal_abs_change_mean": float((m.signal_n - m.signal_o)[both].abs().mean()),
    "common_signal_abs_change_max": float((m.signal_n - m.signal_o)[both].abs().max()),
    "common_signal_change_from_retraining_mean": float((m.signal_n - m.signal_om)[both].abs().mean()),
    "common_signal_corr": float(np.corrcoef(m.signal_o[both], m.signal_n[both])[0, 1]),
}
by = {}
for y in sorted(nc.season.unique()):
    s = m.season == y
    by[int(y)] = {"removed": wl(m.result_o[s & (m._merge == "left_only") & q_o]), "added": wl(m.result_n[s & (m._merge == "right_only") & q_n]),
                  "left": wl(m.result_o[s & both & q_o & ~q_n]), "entered": wl(m.result_n[s & both & ~q_o & q_n]),
                  "kept": wl(m.result_n[s & both & q_o & q_n]), "kept_orig": wl(m.result_o[s & both & q_o & q_n])}
dec["by_season"] = by
json.dump(dec, open(PRIV / "backtest_decomposition.json", "w"), indent=1)
print(json.dumps({k: v for k, v in dec.items() if k != "by_season"}, indent=1)); print(by)
