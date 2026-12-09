"""Signed closing spreads for archived games, from two sources already on disk.

  SBR season files (data/raw/sbro)        2014-15 to 2020-21
  CollegeBasketballData lines (data/raw/cbbd/lines)   2015-16 onward

Output: data/raw/spreads/closing_spreads.parquet (private, never committed).
`market_margin` is the market's expected team2 minus team1 margin, so it is directly
comparable with t2_pts - t1_pts.  Games are matched on season, date and the final score
pair; a match is kept only when it is unique on both sides.
"""
import glob
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
OUT = RAW / "spreads/closing_spreads.parquet"


def number(value):
    if isinstance(value, str) and value.strip().lower() in ("pk", "pick", "p"):
        return 0.0
    return pd.to_numeric(value, errors="coerce")


def sbr_spreads():
    rows = []
    for path in sorted(glob.glob(str(RAW / "sbro/*.xlsx"))):
        year = int(os.path.basename(path)[:4]) + 1
        d = pd.read_excel(path)
        d.columns = [str(c).strip() for c in d.columns]
        for i in range(0, len(d) - 1, 2):
            a, b = d.iloc[i], d.iloc[i + 1]
            try:
                md = int(a["Date"])
                date = pd.Timestamp(year=year - 1 if md // 100 >= 8 else year, month=md // 100, day=md % 100)
            except (ValueError, TypeError):
                continue
            ca, cb, fa, fb = number(a["Close"]), number(b["Close"]), number(a["Final"]), number(b["Final"])
            if pd.isna([ca, cb, fa, fb]).any() or fa == fb:
                continue
            # One row carries the total, the other the favourite's spread.
            if max(ca, cb) < 90 or min(ca, cb) > 50:
                continue
            fav, dog = (fa, fb) if ca < cb else (fb, fa)
            rows.append({"season": year, "date": date, "fav_pts": fav, "dog_pts": dog, "spread": min(ca, cb)})
    return pd.DataFrame(rows)


def cbbd_spreads():
    rows = []
    for path in sorted(glob.glob(str(RAW / "cbbd/lines/*.json"))):
        for g in json.load(open(path, encoding="utf-8")):
            if g.get("homeScore") is None or g.get("awayScore") is None or g["homeScore"] == g["awayScore"]:
                continue
            values = [l["spread"] for l in g.get("lines") or [] if l.get("spread") is not None]
            if not values:
                continue
            date = pd.Timestamp(g["startDate"]).tz_convert("America/New_York").tz_localize(None).normalize()
            # The feed's spread is the home team's number: negative means the home team is favoured.
            rows.append({"season": g["season"], "date": date, "home_pts": g["homeScore"], "away_pts": g["awayScore"],
                         "home_spread": float(np.median(values)), "books": len(values), "game_id": g["gameId"]})
    return pd.DataFrame(rows).drop_duplicates("game_id")


def attach(games, odds, score_cols, value_cols):
    """Unique matches on season, date (same day, then one day either side) and the score pair."""
    odds = odds.copy()
    odds["lo"], odds["hi"] = odds[score_cols].min(axis=1), odds[score_cols].max(axis=1)
    left = games[["season", "muid", "date"]].assign(lo=games[["t1_pts", "t2_pts"]].min(axis=1),
                                                   hi=games[["t1_pts", "t2_pts"]].max(axis=1))
    found = []
    for shift in (0, -1, 1):
        right = odds.assign(date=odds.date + pd.Timedelta(days=shift))
        m = left.merge(right, on=["season", "date", "lo", "hi"])
        m = m[~m.duplicated(["season", "muid"], keep=False) & ~m.duplicated(["season", "date", "lo", "hi"], keep=False)]
        found.append(m)
        left = left[~left.set_index(["season", "muid"]).index.isin(m.set_index(["season", "muid"]).index)]
        odds = odds.drop(index=m.index.intersection(odds.index)) if False else odds
    return pd.concat(found).drop_duplicates(["season", "muid"])[["season", "muid"] + value_cols]


def main():
    games = pd.read_parquet(ROOT / "data/processed/games.parquet",
                            columns=["season", "muid", "date", "team1", "team2", "neutral", "t1_pts", "t2_pts"])
    games["date"] = pd.to_datetime(games.date).dt.normalize()
    games = games.dropna(subset=["t1_pts", "t2_pts"])
    s = attach(games, sbr_spreads(), ["fav_pts", "dog_pts"], ["fav_pts", "spread"])
    c = attach(games, cbbd_spreads(), ["home_pts", "away_pts"], ["home_pts", "home_spread", "books"])
    g = games.merge(s, on=["season", "muid"], how="left").merge(c, on=["season", "muid"], how="left")
    # Orientation comes from the final score, so team order in either source does not matter.
    g["sbr_margin"] = np.where(g.fav_pts == g.t2_pts, g.spread, -g.spread)
    g.loc[g.spread.isna(), "sbr_margin"] = np.nan
    g["cbbd_margin"] = np.where(g.home_pts == g.t2_pts, -g.home_spread, g.home_spread)
    g.loc[g.home_spread.isna(), "cbbd_margin"] = np.nan
    g["market_margin"] = g.sbr_margin.fillna(g.cbbd_margin)
    g["spread_source"] = np.where(g.sbr_margin.notna(), "sbr", np.where(g.cbbd_margin.notna(), "cbbd", None))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    keep = ["season", "muid", "sbr_margin", "cbbd_margin", "cbbd_books" if False else "books", "market_margin", "spread_source"]
    g[keep].to_parquet(OUT, index=False)
    actual = g.t2_pts - g.t1_pts
    both = g.dropna(subset=["sbr_margin", "cbbd_margin"])
    print(g.groupby("season").agg(games=("muid", "size"), sbr=("sbr_margin", "count"), cbbd=("cbbd_margin", "count"),
                                  any=("market_margin", "count")).to_string())
    print(f"overlap {len(both)}: same side and within 1 point {((both.sbr_margin - both.cbbd_margin).abs() <= 1).mean():.3f}, "
          f"opposite sign by 3+ {((both.sbr_margin * both.cbbd_margin < 0) & ((both.sbr_margin - both.cbbd_margin).abs() >= 3)).mean():.4f}")
    for name in ("sbr_margin", "cbbd_margin", "market_margin"):
        d = g.dropna(subset=[name])
        print(f"{name}: {len(d)} games, margin MAE {(actual[d.index] - d[name]).abs().mean():.2f}, "
              f"bias {(d[name] - actual[d.index]).mean():+.2f}, corr {np.corrcoef(d[name], actual[d.index])[0, 1]:.3f}")


if __name__ == "__main__":
    main()
