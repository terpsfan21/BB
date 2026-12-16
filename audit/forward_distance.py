"""Requirement 6 (forward part): grade each game-day lean at the FanDuel spread that stood T hours before tip.
Tiny sample; descriptive only.   Run: python3 audit/forward_distance.py"""
import datetime as dt
import json
import sys

sys.path.insert(0, "src"); sys.path.insert(0, "audit")
import spread_forward as SF
import forward_replay as FR
from common import PRIV

led = SF.read_ledger(PRIV / "forward/spread_v1_ledger_replay.csv")
sk = FR.schedule()
quotes, _, _ = FR.quotes_by_game(FR.archive(), sk)
out = {}
for record in ("original", "gameday"):
    rows = [r for r in led.values() if r["record"] == record and r["qualifies"] == "1" and r.get("settled_utc") and r["first_home_spread"] != ""]
    res = {}
    for hours in (24, 12, 6, 3, 1, 0):
        w = l = p = n = 0; units = 0.0; clv = []
        for r in rows:
            tip, logged = SF.parse_ts(r["tip_utc"]), SF.parse_ts(r["pred_run_ts_utc"])
            cut = tip - dt.timedelta(hours=hours)
            if cut < logged:
                continue                                    # the prediction did not exist yet at that distance
            obs = sorted((q for q in quotes.get(r["gid"], []) if q["ts"] < tip and SF.line_ok(q)), key=lambda q: q["ts"])
            before = [q for q in obs if q["ts"] <= cut] if hours else obs
            if not before:
                continue
            q = before[-1]
            if hours and (cut - q["ts"]).total_seconds() > 3 * 3600:
                continue                                    # nothing seen within 3 hours of that mark: do not pretend
            back_home = r["side"] == "team2"
            result, u = SF.grade(back_home, float(q["pt"]), int(r["away_pts"]), int(r["home_pts"]), q["p1"] if back_home else q["p2"])
            if u is None:
                continue
            n += 1; units += u; w += result == "W"; l += result == "L"; p += result == "P"
            own = lambda s: float(s) if back_home else -float(s)
            clv.append(own(q["pt"]) - own(obs[-1]["pt"]))
        res[hours] = {"n": n, "wins": w, "losses": l, "pushes": p, "units": round(units, 2), "mean_points_vs_close": round(sum(clv) / len(clv), 3) if clv else None}
    out[record] = res
json.dump(out, open(PRIV / "forward/forward_distance.json", "w"), indent=1)
print(json.dumps(out))
