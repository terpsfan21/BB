"""Every Division I box score of the season from ESPN, one row per team and game (append-only).

    python src/box_scores.py            # new finished games, and the last 3 days again for stat corrections
    python src/box_scores.py --all      # every finished game since November 1

data/forward/box_scores.csv.  Used to rebuild and check the model inputs without Torvik."""
import datetime as dt
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_espn_v2 as E2  # noqa: E402

FWD = Path(__file__).resolve().parents[1] / "data/forward"
ET = "America/New_York"
START = dt.date(2026, 11, 1)
URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={i}"
PAIRS = {"fieldGoalsMade-fieldGoalsAttempted": ("fgm", "fga"), "threePointFieldGoalsMade-threePointFieldGoalsAttempted": ("tpm", "tpa"), "freeThrowsMade-freeThrowsAttempted": ("ftm", "fta")}
ONES = {"offensiveRebounds": "oreb", "defensiveRebounds": "dreb", "totalRebounds": "reb", "assists": "ast", "steals": "stl", "blocks": "blk", "turnovers": "to_player",
        "teamTurnovers": "to_team", "totalTurnovers": "to_total", "fouls": "pf", "technicalFouls": "tech", "totalTechnicalFouls": "tech_total", "flagrantFouls": "flagrant"}
STATS = [c for p in PAIRS.values() for c in p] + list(ONES.values())
COLS = ["obs_ts_utc", "espn_id", "date", "neutral", "periods", "home_away", "team_id", "team", "pts", "opp_id"] + STATS


def number(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def finished(day):
    js = E2.fetch(E2.SB.format(d=day.strftime("%Y%m%d")))
    out = []
    for e in js.get("events", []) if isinstance(js, dict) else []:
        c = e["competitions"][0]
        kind = c["status"]["type"]
        if kind.get("completed") and kind.get("name") not in ("STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_FORFEIT"):
            out.append(e)
    return out


def rows_of(event, js, now):
    """Two rows, or none when ESPN has no team totals for the game."""
    c = event["competitions"][0]
    teams = {t["homeAway"]: t for t in c["competitors"]}
    if set(teams) != {"home", "away"}:
        return []
    box = {str(t["team"]["id"]): {s.get("name"): s.get("displayValue") for s in t.get("statistics", [])} for t in ((js or {}).get("boxscore") or {}).get("teams", [])}
    date = str(pd.Timestamp(event["date"]).tz_convert(ET).date())
    out = []
    for me, opp in (("away", "home"), ("home", "away")):
        t = teams[me]
        s = box.get(str(t["team"]["id"]), {})
        r = {"obs_ts_utc": now, "espn_id": str(event["id"]), "date": date, "neutral": int(bool(c.get("neutralSite"))), "periods": c["status"].get("period"), "home_away": me,
             "team_id": str(t["team"]["id"]), "team": t["team"].get("displayName"), "pts": number(t.get("score")), "opp_id": str(teams[opp]["team"]["id"])}
        for name, (a, b) in PAIRS.items():
            v = str(s.get(name) or "").split("-")
            r[a], r[b] = (number(v[0]), number(v[1])) if len(v) == 2 else (None, None)
        r.update({short: number(s.get(name)) for name, short in ONES.items()})
        out.append(r)
    return out if all(r["fga"] for r in out) else []


def main(everything=False):
    path = FWD / "box_scores.csv"
    old = pd.read_csv(path, dtype={"espn_id": str, "team_id": str, "opp_id": str}) if path.exists() else pd.DataFrame(columns=COLS)
    if list(old.columns) != COLS:                                    # new statistics were added: read the season again
        old = pd.DataFrame(columns=COLS)
        path.unlink()
    now = dt.datetime.now(dt.timezone.utc)
    today = pd.Timestamp(now).tz_convert(ET).date()
    first = START if everything or old.empty else today - dt.timedelta(days=3)
    days = [first + dt.timedelta(days=k) for k in range((today - first).days + 1)]
    with ThreadPoolExecutor(6) as ex:
        events = list({str(e["id"]): e for d in ex.map(finished, days) for e in d}.values())
    with ThreadPoolExecutor(12) as ex:
        got = list(ex.map(lambda e: E2.fetch(URL.format(i=e["id"])), events))
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, none = [], 0
    for e, js in zip(events, got):
        r = rows_of(e, js if isinstance(js, dict) else None, stamp)
        none += not r
        rows += r
    key, val = ["espn_id", "team_id"], [c for c in COLS if c != "obs_ts_utc"]
    text = lambda r: tuple("" if v is None or v != v else f"{v:g}" if isinstance(v, (int, float)) else str(v) for v in (r[c] for c in val))
    have = {(r["espn_id"], r["team_id"]): text(r) for r in old.to_dict("records")}
    new = [r for r in rows if have.get((r["espn_id"], r["team_id"])) != text(r)]
    if new:
        pd.DataFrame(new, columns=COLS).to_csv(path, mode="a", header=not path.exists(), index=False)
    print(f"box scores {stamp}: {len(events)} finished games checked from {days[0]}, {len(new)} team rows added or corrected, {none} games without team totals")


if __name__ == "__main__":
    main("--all" in sys.argv)
