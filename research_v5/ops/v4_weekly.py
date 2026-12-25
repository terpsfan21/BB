"""Seal V4's coefficients for each game week. Automated and blind: it prints counts and dates, never errors or accuracy.

Same rule as the historical V4 (research_v4/regime.py and team_check.py): DraftKings records of this season dated before the
Monday of the game week less 7 days, the latest 1,100 of them; intercept and slope of the V3 forecast error with 300 pseudo
records at zero correction; then each school's residual sum divided by its appearances plus 25. When the cap falls inside
a day, the highest game ids of that day are kept (the historical code left this to an unstable sort).

Labels are the open and close that ESPN's public odds record shows for finished games, the same source as the historical
archive. The paper-trading journals are never read. V3 forecasts for past games are rebuilt with the D-4 cutoff through the
sealed-bundle code; they are training inputs and are not called predictions.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import argparse
import csv
import datetime as dt
import json
import subprocess
import sys
from zoneinfo import ZoneInfo

import numpy as np

from .journal import OPS, ROOT, iso, now

SEASON_START = dt.date(2026, 11, 2)
EMBARGO, CAP, PRIOR, TEAM_PRIOR = 7, 1100, 300, 25
DK = {"DraftKings", "Draft Kings"}
COLS = ["game_id", "date", "team1", "team2", "open", "close", "v3", "received_utc", "label_source"]


def fit(rows, week):
    """rows: date, game_id, team1, team2, v3, move. Closed form of the ridge correction, then shrunken team residuals."""
    cut = week - dt.timedelta(days=EMBARGO)
    h = sorted((r for r in rows if r["date"] < cut), key=lambda r: (r["date"], r["game_id"]))[-CAP:]
    x, y = np.array([r["v3"] for r in h], float), np.array([r["move"] for r in h], float)
    a = np.array([[len(h) + PRIOR, x.sum()], [x.sum(), x @ x + PRIOR]])
    b0, b1 = np.linalg.solve(a, [y.sum(), x @ y + PRIOR]) if h else (0., 1.)
    residual = y - b0 - b1 * x
    n, total = Counter(), Counter()
    for r, e in zip(h, residual):
        for team in (r["team1"], r["team2"]):
            n[team] += 1
            total[team] += float(e)
    return dict(week=week.isoformat(), intercept=float(b0), slope=float(b1 - 1), teams={k: total[k] / (n[k] + TEAM_PRIOR) for k in sorted(n)},
                n=len(h), trained_from=h[0]["date"].isoformat() if h else "", trained_through=h[-1]["date"].isoformat() if h else "")


def monday(day):
    return day - dt.timedelta(days=day.weekday())


def espn_labels(ids):
    """Open and close from ESPN's record of each finished game. Missing games stay missing."""
    sys.path.insert(0, str(ROOT / "src"))
    import fetch_espn_v2 as E2
    out = {}
    with ThreadPoolExecutor(6) as ex:
        for i, odds in ex.map(E2.event_odds, ids):
            for o in odds if odds != "FAILED" else []:
                if o["provider"] in DK and (o["open"] or {}).get("total") is not None and (o["close"] or {}).get("total") is not None:
                    out[str(i)] = (float(o["open"]["total"]), float(o["close"]["total"]))
    return out


def saved_labels():
    """The season's records already logged by the public forward log."""
    r = subprocess.run(["git", "-C", str(ROOT), "show", "HEAD:data/forward/lines.csv"], capture_output=True, text=True, check=True)
    out = {}
    for x in csv.DictReader(r.stdout.splitlines()):
        if x["source"] == "espn" and x["observed"] == "post_game" and x["provider"] in DK and x["open_total"] and x["close_total"]:
            out[x["espn_id"]] = (float(x["open_total"]), float(x["close_total"]), x["obs_ts_utc"])
    return out


def update_labels(through):
    """Add every finished slate up to `through` to the private training table."""
    from .ingest import retrospective_states
    path = OPS / "v4/training.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(path.open())) if path.exists() else []
    mark = OPS / "v4/slates_done.json"
    done = json.loads(mark.read_text()) if mark.exists() else {}
    logged = saved_labels()
    day = SEASON_START
    while day <= through:
        if day.isoformat() not in done:
            states = [s for s in retrospective_states(day) if s["status"] == "ready"]
            need = [str(s["game_id"]) for s in states]
            stamp = iso(now())
            fresh = espn_labels([g for g in need if g not in logged])
            new = []
            for s in states:
                g = str(s["game_id"])
                label = logged[g][:2] if g in logged else fresh.get(g)
                if label is None or not (80 <= label[0] <= 250 and 80 <= label[1] <= 250):
                    continue
                c = s["curve"]
                v3 = c["offset"] + sum(b * min(max(k * label[0] + a, -5.), 5.) for k, a, b in c["terms"])
                new.append(dict(game_id=g, date=day.isoformat(), team1=s["team1"], team2=s["team2"], open=label[0], close=label[1], v3=repr(v3),
                                received_utc=logged[g][2] if g in logged else stamp, label_source="forward_log" if g in logged else "espn"))
            with path.open("a", newline="") as f:
                w = csv.DictWriter(f, COLS)
                if f.tell() == 0:
                    w.writeheader()
                w.writerows(new)
            rows += new
            done[day.isoformat()] = dict(states=len(states), labels=len(new))
            mark.write_text(json.dumps(done))
        day += dt.timedelta(days=1)
    return [dict(date=dt.date.fromisoformat(r["date"]), game_id=r["game_id"], team1=r["team1"], team2=r["team2"], v3=float(r["v3"]),
                 move=float(r["close"]) - float(r["open"])) for r in rows], done


def run(at=None):
    t = at or now()
    # A slate's records count as complete from noon Eastern the day after it.
    local = t.astimezone(ZoneInfo("America/New_York"))
    complete = local.date() - dt.timedelta(days=1 if local.hour >= 12 else 2)
    weeks = [w for w in (monday(local.date()), monday(local.date()) + dt.timedelta(days=7))
             if w - dt.timedelta(days=EMBARGO + 1) <= complete and not (OPS / f"v4/{w}.json").exists()]
    if not weeks:
        print("v4 weekly: nothing to seal")
        return
    rows, done = update_labels(max(weeks) - dt.timedelta(days=EMBARGO + 1))
    for w in weeks:
        c = fit(rows, w)
        if c["n"] < 1:
            raise SystemExit(f"v4 weekly: no training records for {w}")
        c.update(sealed_utc=iso(now()), rule="v4-team-weekly-2026.1")
        tmp = OPS / f"v4/{w}.json.part"
        tmp.write_text(json.dumps(c, sort_keys=True))
        tmp.replace(OPS / f"v4/{w}.json")
        print(f"v4 weekly: sealed week {w}, {c['n']} records dated {c['trained_from']} to {c['trained_through']}, {len(c['teams'])} teams")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    run()
