"""Rebuilds the headline records from the exported CSV files with none of the project's code.  Standard library only.

    python recalculate.py <folder holding live_bets.csv and historical_spread_bets.csv> [results.json]"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent)
rows = list(csv.DictReader(open(folder / "live_bets.csv", encoding="utf-8")))
bad = []


def grade(r):
    if not r["away_pts"] or not r["home_pts"] or not r["line"] or not r["price"]:
        return None
    a, h, n, p = (float(r[k]) for k in ("away_pts", "home_pts", "line", "price"))
    m = {"home": h - a + n, "away": a - h + n, "over": a + h - n, "under": n - a - h}[r["side"]]
    win = p / 100 if p > 0 else 100 / -p
    return ("W", win) if m > 0 else ("L", -1.0) if m < 0 else ("P", 0.0)


T = defaultdict(lambda: [0, 0, 0, 0.0])
for r in rows:
    g = grade(r)
    if g is None:
        if r["outcome"] in ("W", "L", "P"):
            bad.append(("graded without line, price or score", r))
        continue
    if g[0] != r["outcome"] or abs(g[1] - float(r["profit"])) > 1e-4:
        bad.append((g, r))
    if r["priced_at"] in ("FIRST_VERIFIED",) and r["status"] != "VALID":
        bad.append(("entry not verified", r))
    if r["seen_utc"] and r["seen_utc"] >= r["tip_utc"]:
        bad.append(("quote not before tip", r))
    if r["seen_utc"] and r["priced_at"] in ("FIRST_VERIFIED", "FIRST_SEEN_UNCHECKED") and r["seen_utc"] < r["logged_utc"]:
        bad.append(("quote before prediction", r))
    t = T[(r["bet_file"], r["record"], r["priced_at"])]
    t["WLP".index(g[0])] += 1
    t[3] += g[1]
seen = defaultdict(int)
for r in rows:
    seen[(r["bet_file"], r["record"], r["priced_at"], r["event_id"])] += 1
bad += [("two bets on one game in one record", k) for k, n in seen.items() if n > 1]
print(f"{len(rows):,} live rows, {len(bad)} disagreements")
for k, (w, l, p, u) in sorted(T.items()):
    print(f"  {k[0]:18} {k[1]:20} {k[2]:21} {w}-{l}-{p}  {u:+.2f} units  {100 * u / (w + l + p):+.1f}%")

H = defaultdict(lambda: [0, 0, 0, 0.0])
for r in csv.DictReader(open(folder / "historical_spread_bets.csv", encoding="utf-8")):
    d = float(r["actual_home_margin"]) - float(r["market_home_margin"])
    d = d if r["side"] == "home" else -d
    o = "W" if d > 0 else "L" if d < 0 else "P"
    if o != r["outcome"] or abs(float(r["signal"])) < 1 or (float(r["signal"]) > 0) != (r["side"] == "home"):
        bad.append(("historical", r))
    H[r["evaluation"]]["WLP".index(o)] += 1
    H[r["evaluation"]][3] += {"W": 100 / 110, "L": -1, "P": 0}[o]
for k, (w, l, p, u) in sorted(H.items()):
    print(f"  backtest {k}: {w:,}-{l:,}-{p}  {100 * u / (w + l + p):+.2f}%")

if len(sys.argv) > 2:
    z = json.load(open(sys.argv[2], encoding="utf-8"))
    names = {"FIRST_VERIFIED": "entry", "LAST_BEFORE_TIP": "close", "DELAY_5_MIN": "delay5", "DELAY_15_MIN": "delay15", "DELAY_30_MIN": "delay30", "DELAY_60_MIN": "delay60", "ESPN_DK_OPEN": "dk_open", "ESPN_DK_CLOSE": "dk_close"}
    n = 0
    for (m, rec, at), (w, l, p, u) in T.items():
        x = z["live_records"].get(m, {}).get(rec, {}).get(names.get(at, ""))
        if x:
            n += 1
            if (w, l, p) != (x["wins"], x["losses"], x["pushes"]) or abs(u - x["units"]) > .01:
                bad.append(("published record differs", m, rec, at, (w, l, p, round(u, 3)), x))
    for k, v in H.items():
        x = z["historical"]["runs"][k]["all"]
        n += 1
        if tuple(v[:3]) != (x["wins"], x["losses"], x["pushes"]):
            bad.append(("published backtest differs", k, v, x))
    print(f"{n} published records compared")
for b in bad[:10]:
    print("PROBLEM", b)
print("ALL AGREE" if not bad else f"{len(bad)} PROBLEMS")
sys.exit(bool(bad))
