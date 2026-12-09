"""Play-by-play from the CollegeBasketballData.com API, reduced to one row per possession.

Source: GET https://api.collegebasketballdata.com/plays/date?date=YYYY-MM-DD  (documented REST API,
free key, 1,000 requests a month on the free tier).  One request returns every play of every game
that day, so a season costs about 150 requests.  The key is never read here: in the cloud session
the network proxy attaches it; elsewhere set CBBD_API_KEY.

The raw day files are large (up to ~90 MB) and are not kept.  Each day is reduced to
  data/raw/cbbd/poss/<season>/<date>.parquet    one row per possession
  data/raw/cbbd/games/<season>/<date>.parquet   one row per game
and `consolidate` writes data/processed/pbp_poss_<season>.parquet and pbp_games_<season>.parquet.

Possessions are built only from events that show who has the ball (field-goal attempts, free
throws, turnovers).  A possession is a maximal run of such events by one team inside a period.
Rebounds are ignored for this purpose because the feed often lists a rebound before the shot it
follows when both carry the same clock time.

Usage
  python3 src/fetch_cbbd_pbp.py fetch 2022 2026 [--max-requests N] [--workers 1]
  python3 src/fetch_cbbd_pbp.py consolidate
"""
import concurrent.futures as cf
import datetime as dt
import glob
import json
import os
import sys
import time
import urllib.error
import urllib.request

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RAW = os.path.join(ROOT, "data", "raw", "cbbd")
PROC = os.path.join(ROOT, "data", "processed")
API = "https://api.collegebasketballdata.com"

SHOTS = {"JumpShot", "LayUpShot", "DunkShot", "TipShot", "Three Point Jump Shot"}
FT = {"MadeFreeThrow"}                       # the feed uses this type for made and missed free throws
START = ["period", "made", "dreb", "steal", "deadball"]


def get(path):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    if os.environ.get("CBBD_API_KEY"):
        h["Authorization"] = "Bearer " + os.environ["CBBD_API_KEY"]
    for wait in (0, 5, 20, 60, 180):                 # the API allows little or no concurrency: back off on 429
        time.sleep(wait)
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(API + path, headers=h), timeout=300).read())
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
    raise RuntimeError("HTTP 429 after retries")


def reduce_day(plays):
    """-> (possessions DataFrame, games DataFrame) for one day's plays."""
    by = {}
    for p in plays:
        by.setdefault(p["gameId"], []).append(p)
    poss, games = [], []
    for gid, g in by.items():
        home = next((p["team"] for p in g if p["isHomeTeam"] is True), None)
        away = next((p["team"] for p in g if p["isHomeTeam"] is False), None)
        home_id = next((p["teamId"] for p in g if p["isHomeTeam"] is True), None)
        away_id = next((p["teamId"] for p in g if p["isHomeTeam"] is False), None)
        # stable sort: period, then clock running down; ties keep feed order
        g = sorted(g, key=lambda p: (p["period"] or 0, -(p["secondsRemaining"] if p["secondsRemaining"] is not None else -1)))
        steal_at = {(p["period"], p["secondsRemaining"]) for p in g if p["playType"] == "Steal"}
        n0 = len(poss)
        cur = None                                   # the open possession
        prev_end = None                              # (period, sec, start_type for the next possession)
        hs = as_ = 0                                 # running score before the current event
        for p in g:
            pt, per, sec, ih = p["playType"], p["period"], p["secondsRemaining"], p["isHomeTeam"]
            is_shot, is_ft = pt in SHOTS, pt in FT
            is_to = pt.endswith("Turnover")
            if not (is_shot or is_ft or is_to) or ih is None or sec is None:
                continue
            si = p.get("shotInfo") or {}
            made = bool(si.get("made")) if (is_shot or is_ft) else False
            val = (p.get("scoreValue") or 0) if made else 0
            if is_ft:
                val = 1 if made else 0
            if cur is None or cur["off_home"] != ih or cur["period"] != per:
                if cur is not None:
                    poss.append(cur)
                if prev_end is None or prev_end[0] != per:
                    st, start_sec = "period", (1200 if per <= 2 else 300)
                else:
                    st, start_sec = prev_end[2], prev_end[1]
                cur = {"game_id": gid, "period": per, "off_home": ih, "start_type": st, "start_sec": start_sec,
                       "first_sec": sec, "end_sec": sec, "margin_start": (hs - as_) if ih else (as_ - hs),
                       "pts": 0, "fga": 0, "fg3a": 0, "rim": 0, "fgm": 0, "fta": 0, "ftm": 0, "tov": 0}
            cur["end_sec"] = sec
            cur["pts"] += val
            if is_shot:
                cur["fga"] += 1
                cur["fgm"] += made
                rng = si.get("range")
                cur["fg3a"] += (rng == "three_pointer") or (p.get("scoreValue") == 3)
                cur["rim"] += rng == "rim"
            elif is_ft:
                cur["fta"] += 1
                cur["ftm"] += made
            else:
                cur["tov"] += 1
            if ih:
                hs += val
            else:
                as_ += val
            nxt = "made" if made else ("steal" if is_to and (per, sec) in steal_at else ("deadball" if is_to else "dreb"))
            prev_end = (per, sec, nxt)
        if cur is not None:
            poss.append(cur)
        last = max(g, key=lambda p: (p["homeScore"] or 0) + (p["awayScore"] or 0))
        p0 = g[0]
        games.append({"game_id": gid, "espn_id": str(p0.get("gameSourceId") or ""), "season": p0["season"],
                      "game_date": (p0.get("gameStartDate") or "")[:10], "game_type": p0.get("gameType"),
                      "home": home, "away": away, "home_id": home_id, "away_id": away_id,
                      "home_final": last["homeScore"], "away_final": last["awayScore"],
                      "pbp_home_pts": hs, "pbp_away_pts": as_, "n_plays": len(g), "n_poss": len(poss) - n0,
                      "periods": max((p["period"] or 0) for p in g),
                      "has_on_floor": bool(p0.get("onFloor"))})
    P = pd.DataFrame(poss)
    if len(P):
        P["start_type"] = pd.Categorical(P.start_type, categories=START)
        for c in ("period", "pts", "fga", "fg3a", "rim", "fgm", "fta", "ftm", "tov"):
            P[c] = P[c].astype("int16")
        for c in ("start_sec", "first_sec", "end_sec", "margin_start"):
            P[c] = P[c].astype("int16")
    return P, pd.DataFrame(games)


def season_days(season):
    g = pd.read_parquet(os.path.join(PROC, "games.parquet"), columns=["season", "date"])
    d = g[g.season == season].date
    return [x.date() for x in pd.date_range(d.min(), d.max() + pd.Timedelta(days=1))]


def do_day(season, day):
    pp, gp = (f"{RAW}/{k}/{season}/{day}.parquet" for k in ("poss", "games"))
    plays = get(f"/plays/date?date={day}")
    P, G = reduce_day(plays) if plays else (pd.DataFrame(), pd.DataFrame())
    for d in (os.path.dirname(pp), os.path.dirname(gp)):
        os.makedirs(d, exist_ok=True)
    P.to_parquet(pp, index=False)
    G.to_parquet(gp, index=False)                    # an empty file marks a day with no games as done
    return day, len(G), len(P)


def fetch(s0, s1, max_requests, workers):
    todo = [(s, d) for s in range(s1, s0 - 1, -1) for d in season_days(s)
            if not os.path.exists(f"{RAW}/games/{s}/{d}.parquet")]
    print(f"days to fetch: {len(todo)}; budget {max_requests}", flush=True)
    todo = todo[:max_requests]
    done = 0
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(do_day, s, d): (s, d) for s, d in todo}
        for f in cf.as_completed(futs):
            s, d = futs[f]
            try:
                day, ng, npos = f.result()
                done += 1
                if done % 20 == 0 or ng == 0:
                    print(f"{dt.datetime.utcnow():%H:%M:%S} {done}/{len(todo)} {s} {day}: {ng} games, {npos} possessions", flush=True)
            except Exception as e:
                print(f"FAILED {s} {d}: {e}", flush=True)
                if "429" in str(e) or "401" in str(e) or "403" in str(e):
                    print("stopping: the API refused the request", flush=True)
                    for x in futs:
                        x.cancel()
                    break
    print(f"fetched {done} days", flush=True)


def consolidate():
    for sd in sorted(glob.glob(f"{RAW}/games/*")):
        s = os.path.basename(sd)
        G = [pd.read_parquet(p) for p in sorted(glob.glob(f"{sd}/*.parquet"))]
        G = [x for x in G if len(x)]
        if not G:
            continue
        G = pd.concat(G).drop_duplicates("game_id")
        P = [pd.read_parquet(p) for p in sorted(glob.glob(f"{RAW}/poss/{s}/*.parquet"))]
        P = pd.concat([x for x in P if len(x)])
        P = P[P.game_id.isin(G.game_id)].drop_duplicates(["game_id", "period", "off_home", "start_sec", "first_sec", "end_sec"])
        G.to_parquet(f"{PROC}/pbp_games_{s}.parquet", index=False)
        P.to_parquet(f"{PROC}/pbp_poss_{s}.parquet", index=False, compression="zstd")
        print(s, "games", len(G), "possessions", len(P), "days", len(glob.glob(f"{sd}/*.parquet")))


if __name__ == "__main__":
    if sys.argv[1] == "fetch":
        a = sys.argv[2:]
        mr = int(a[a.index("--max-requests") + 1]) if "--max-requests" in a else 10 ** 6
        w = int(a[a.index("--workers") + 1]) if "--workers" in a else 1
        fetch(int(a[0]), int(a[1]), mr, w)
    else:
        consolidate()
