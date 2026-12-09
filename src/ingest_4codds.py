"""Read 4codds CSV exports that the owner downloads by hand and uploads (the site is not crawled).

Each export row holds, per game, the main total and the best over and under price with its book
and limit, among whatever books the owner's 4codds screen was filtered to.  Rows are matched to
the forward log and appended to data/raw/4codds/price_shop.csv, which is NOT committed (the repo
is public).  src/daily_view.py reads that file.

  python3 src/ingest_4codds.py <export.csv> [<export.csv> ...]
"""
import difflib
import os
import re
import sys

import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "data", "raw", "4codds", "price_shop.csv")
COLS = ["obs_ts_utc", "file", "espn_id", "muid", "game_date", "total", "over_price", "over_book", "over_limit",
        "under_price", "under_book", "under_limit"]


def norm(s):
    s = str(s).lower().replace("state", "st").replace("saint", "st").replace(".", "").replace("'", "")
    s = re.sub(r"\bcs\b", "cal st", s).replace("ipfw", "purdue fort wayne").replace("se missouri", "southeast missouri")
    s = s.replace("california baptist", "cal baptist").replace("umkc", "kansas city")
    return re.sub(r"[^a-z ]", "", s).strip()


def pair(a, b):
    return "|".join(sorted([norm(a), norm(b)]))


def ingest(path):
    m = re.search(r"(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})\.csv$", path)
    if not m:
        raise SystemExit(f"cannot read the export time from the file name: {path}")
    ts = pd.Timestamp(f"{m.group(1)} {m.group(2)}:{m.group(3)}", tz="America/New_York").tz_convert("UTC")   # export names carry local (ET) time
    c = pd.read_csv(path)
    p = pd.read_csv(os.path.join(ROOT, "data", "forward", "predictions.csv"), dtype=str).drop_duplicates("muid", keep="last")
    rows, missed = [], []
    for r in c.to_dict("records"):
        if pd.isna(r.get("Total")):
            continue
        day = str(r["Start"])[:10]
        cand = p[p.game_date == day]
        if not len(cand):
            missed.append(r["Game"])
            continue
        key = pair(r["Away"], r["Home"])
        sc = cand.apply(lambda x: difflib.SequenceMatcher(None, key, pair(x.team1_away, x.team2_home)).ratio(), axis=1)
        if sc.max() < 0.75:
            missed.append(r["Game"])
            continue
        g = cand.loc[sc.idxmax()]
        rows.append({"obs_ts_utc": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "file": os.path.basename(path)[-40:], "espn_id": g.espn_id, "muid": g.muid,
                     "game_date": day, "total": r["Total"], "over_price": r.get("Over"), "over_book": r.get("Over book"), "over_limit": r.get("Over limit"),
                     "under_price": r.get("Under"), "under_book": r.get("Under book"), "under_limit": r.get("Under limit")})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    new = pd.DataFrame(rows, columns=COLS)
    if os.path.exists(OUT):
        old = pd.read_csv(OUT, dtype=str)
        new = new[~new.file.isin(old.file)]
    new.to_csv(OUT, mode="a", header=not os.path.exists(OUT), index=False)
    print(f"{os.path.basename(path)[-40:]}: {len(c)} rows, matched {len(rows)}, added {len(new)}, unmatched {missed}")


if __name__ == "__main__":
    for f in sys.argv[1:]:
        ingest(f)
