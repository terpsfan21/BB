"""Pull current college basketball totals for a few books from the PropLine API (free tier).

One request per run returns every game.  Kept: the main full-game total (not alternates, not team
totals, not live) at the books in BOOKS.  Rows are matched to the forward log and appended, when
the number or price changed, to data/raw/propline/totals.csv, which is NOT committed: PropLine's
terms allow local storage for research but not republishing the data in bulk, and this repo is
public.  src/daily_view.py reads that file.  Caesars is not on PropLine's free tier.

The key is sent in the X-API-Key header: from PROPLINE_API_KEY if set, otherwise the cloud
environment's network proxy adds it.

  python3 src/fetch_propline.py
"""
import datetime as dt
import difflib
import json
import os
import sys
import urllib.request

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ingest_4codds import pair       # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "data", "raw", "propline", "totals.csv")
URL = "https://api.prop-line.com/v1/sports/basketball_ncaab/odds?markets=totals&bookmakers="
BOOKS = {"fanduel": "FanDuel", "betmgm": "BetMGM", "draftkings": "DraftKings", "pinnacle": "Pinnacle"}
COLS = ["obs_ts_utc", "espn_id", "muid", "game_date", "book", "total", "over_price", "under_price", "book_ts_utc"]


def fetch():
    """Returns (rows added, requests left today)."""
    h = {"User-Agent": "cbb-totals-research", "Accept": "application/json", "X-API-Key": os.environ.get("PROPLINE_API_KEY", "proxy-injected")}
    r = urllib.request.urlopen(urllib.request.Request(URL + ",".join(BOOKS), headers=h), timeout=120)
    left = r.headers.get("X-Daily-Remaining")
    ev = json.loads(r.read())
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    p = pd.read_csv(os.path.join(ROOT, "data", "forward", "predictions.csv"), dtype=str).drop_duplicates("muid", keep="last")
    rows = []
    for e in ev:
        if e.get("live") or e["commence_time"] <= now:
            continue
        day = str(pd.Timestamp(e["commence_time"]).tz_convert("America/New_York").date())
        cand = p[p.game_date == day]
        if not len(cand):
            continue
        ak, hk = e.get("away_team_key"), e.get("home_team_key")
        if not ak or not hk or ak == hk:
            continue                  # duplicate or mislabelled listing: PropLine has no clean team key for it
        key = pair(ak.replace("_", " "), hk.replace("_", " "))    # the keys carry no mascot, unlike some of the names
        sc = cand.apply(lambda x: difflib.SequenceMatcher(None, key, pair(x.team1_away, x.team2_home)).ratio(), axis=1)
        if sc.max() < 0.75:
            continue
        g = cand.loc[sc.idxmax()]
        for b in e.get("bookmakers", []):
            for m in b.get("markets", []):
                if (b["key"] not in BOOKS or m.get("key") != "totals" or m.get("line_type") != "main" or m.get("team")
                        or m.get("period") or m.get("suspended_at")):
                    continue
                o = {x["name"]: x for x in m["outcomes"]}
                if "Over" in o and "Under" in o and o["Over"].get("point") is not None:
                    rows.append({"obs_ts_utc": now, "espn_id": g.espn_id, "muid": g.muid, "game_date": day, "book": BOOKS[b["key"]],
                                 "total": float(o["Over"]["point"]), "over_price": o["Over"].get("price"), "under_price": o["Under"].get("price"),
                                 "book_ts_utc": m.get("last_update")})
    new = pd.DataFrame(rows, columns=COLS)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    if os.path.exists(OUT) and len(new):
        old = pd.read_csv(OUT, dtype={"espn_id": str}).drop_duplicates(["muid", "book"], keep="last")
        sig = lambda d: [(r.muid, r.book, float(r.total), float(r.over_price), float(r.under_price)) for r in d.itertuples()]   # noqa: E731
        seen = set(sig(old))
        new = new[[x not in seen for x in sig(new)]]
    new.to_csv(OUT, mode="a", header=not os.path.exists(OUT), index=False)
    with open(os.path.join(os.path.dirname(OUT), "last_poll.txt"), "w") as f:
        f.write(now)
    return len(new), left


if __name__ == "__main__":
    n, left = fetch()
    print(f"propline: {n} new or changed totals, {left} requests left today")
