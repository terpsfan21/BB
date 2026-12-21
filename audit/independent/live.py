"""Sections 2, 3, 4 and 11 inputs: validate every quote, regrade every live bet, reconcile with the original grades.

Writes (private)  corrected ledgers, bet-level export, quote incident log
Writes (public)   LIVE_LEDGER_RECONCILIATION.csv without routine PropLine numbers, results.json sections
"""
import json

import numpy as np
import pandas as pd

from ia_common import FWD, OUT, PRIV, RAW, IQ, L, finals, save, validated

v = validated()
bets, logs, espn_rows = L.build_bets(FWD, v, finals())
for m, d in bets.items():
    d.to_csv(PRIV / f"bets_{m}.csv", index=False)
IQ.incident_log(v).to_csv(PRIV / "quote_incidents.csv", index=False)
rec = L.reconcile(bets, pd.read_csv(RAW / "leans/spread_v1_ledger.csv"), json.loads((PRIV / "hub_track_record.json").read_text())["v1"])
rec.to_csv(PRIV / "LIVE_LEDGER_RECONCILIATION_full.csv", index=False)
pub = rec.copy()
hide = pub.graded_at.str.startswith("FanDuel") & ~(pub.dashboard_needs_correction | pub.discrepancy_source.ne("NONE"))
pub.loc[hide, ["original_line", "independent_line"]] = np.nan          # PropLine terms: routine quotes stay in the private repository
pub.to_csv(OUT / "LIVE_LEDGER_RECONCILIATION.csv", index=False)

res = L.summaries(bets)
save("live_records", res)
KEYS = L.KEYS
inc = IQ.incident_log(v)
save("quotes", {"rules": IQ.RULES_VERSION, "archive_rows_judged": len(v), "status": v.status.value_counts().to_dict(),
                "by_reason": v[v.status != "VALID"].groupby(["status", "reasons"]).size().rename("n").reset_index().to_dict("records"),
                "flags": v["flags"].str.get_dummies("|").sum().to_dict(), "incidents": len(inc), "feed_events": int(v.pl_event.nunique()),
                "events_unmatched": int(v[v.match != "exact"].pl_event.nunique() if "match" in v else 0),
                "espn_log": {"rows": len(espn_rows), "after_tip": int((espn_rows.reasons == "AFTER_TIP").sum()),
                             "price_missing": int((espn_rows.reasons == "PRICE_MISSING_OR_IMPOSSIBLE").sum()),
                             "price_recovered": int(espn_rows["flags"].str.startswith("PRICE_FROM").sum())}})
ch = rec[rec.discrepancy_source.ne("NONE")]
save("reconciliation", {"rows": len(rec), "grade_or_profit_changed": int(rec.dashboard_needs_correction.sum()), "by_source": ch.discrepancy_source.value_counts().to_dict(),
                        "missing_bets": int(rec.discrepancy_source.str.startswith("BET_MISSING").sum()), "changes": rec[rec.dashboard_needs_correction].drop(columns=["signal"]).to_dict("records")})
if __name__ == "__main__":
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_colwidth", 230)
    print(rec.groupby(["model", "record", "graded_at"]).agg(n=("event_id", "size"), old=("original_profit", "sum"), new=("corrected_profit", "sum"), changed=("dashboard_needs_correction", "sum")).to_string())
    print(ch[["model", "record", "graded_at", "away", "home", "original_grade", "independent_grade", "original_profit", "corrected_profit", "discrepancy_source", "evidence"]].to_string())
    for m in res:
        for r_ in ("original", "gameday"):
            for k in KEYS[m]:
                z = res[m][r_][k]
                print(m, r_, k, {a: (round(b, 2) if isinstance(b, float) else b) for a, b in z.items() if a in ("bets", "wins", "losses", "pushes", "no_line", "no_price", "units", "roi_pct", "roi_lo", "roi_hi", "win_pct", "break_even_pct", "max_drawdown")})
