"""Raw closing-spread source records with stable, auditable identifiers and team names.

Reads only files already on disk (data/raw/sbro, data/raw/cbbd/lines).  Every record keeps a
`src_id` that never changes through matching:
  SBR   sbr:<file>:<sheet>:<first row>-<second row>   (spreadsheet rows, 1-based with the header as row 1)
  CBBD  cbbd:<gameId>
"""
import glob
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"


def number(value):
    if isinstance(value, str) and value.strip().lower() in ("pk", "pick", "p"):
        return 0.0
    return pd.to_numeric(value, errors="coerce")


def _split(x, y):
    """One row of an SBR pair carries the total and the other the favourite's spread.
    Returns (spread, index of the favourite's row) or (nan, None) when the pair is not usable."""
    if pd.isna(x) or pd.isna(y) or max(x, y) < 90 or min(x, y) > 50:
        return np.nan, None
    return (x, 0) if x < y else (y, 1)


def sbr_records(pattern=None):
    rows = []
    for path in sorted(glob.glob(pattern or str(RAW / "sbro/*.xlsx"))):
        name = os.path.basename(path)
        year = int(name[:4]) + 1
        book = pd.read_excel(path, sheet_name=None)
        for sheet, d in book.items():
            d.columns = [str(c).strip() for c in d.columns]
            for i in range(0, len(d) - 1, 2):
                a, b = d.iloc[i], d.iloc[i + 1]
                try:
                    md = int(a["Date"])
                    date = pd.Timestamp(year=year - 1 if md // 100 >= 8 else year, month=md // 100, day=md % 100)
                except (ValueError, TypeError):
                    continue
                fa, fb = number(a["Final"]), number(b["Final"])
                spread, fav = _split(number(a["Close"]), number(b["Close"]))
                if pd.isna([fa, fb]).any() or fa == fb or fav is None:
                    continue
                o_spread, o_fav = _split(number(a["Open"]), number(b["Open"]))
                rows.append({"src_id": f"sbr:{name}:{sheet}:{i + 2}-{i + 3}", "season": year, "date": date,
                             "name_a": str(a["Team"]).strip(), "name_b": str(b["Team"]).strip(),
                             "vh_a": str(a.get("VH", "")).strip(), "vh_b": str(b.get("VH", "")).strip(),
                             "pts_a": float(fa), "pts_b": float(fb),
                             # spread_b: the line on side b (negative when b is favoured)
                             "spread_b": -spread if fav == 1 else spread,
                             "open_spread_b": np.nan if o_fav is None else (-o_spread if o_fav == 1 else o_spread),
                             "books": 1})
    return pd.DataFrame(rows)


def cbbd_records(pattern=None):
    rows = []
    for path in sorted(glob.glob(pattern or str(RAW / "cbbd/lines/*.json"))):
        for g in json.load(open(path, encoding="utf-8")):
            if g.get("homeScore") is None or g.get("awayScore") is None or g["homeScore"] == g["awayScore"]:
                continue
            values = [l["spread"] for l in g.get("lines") or [] if l.get("spread") is not None]
            if not values:
                continue
            opens = [float(l["spreadOpen"]) for l in g.get("lines") or [] if l.get("spreadOpen") is not None]
            start = pd.Timestamp(g["startDate"])
            rows.append({"src_id": f"cbbd:{g['gameId']}", "season": g["season"],
                         "date": start.tz_convert("America/New_York").tz_localize(None).normalize(),
                         "start_utc": start.tz_convert("UTC").tz_localize(None),
                         "name_a": g["awayTeam"], "name_b": g["homeTeam"], "vh_a": "V", "vh_b": "H",
                         "pts_a": float(g["awayScore"]), "pts_b": float(g["homeScore"]),
                         # the feed's spread is the home team's number: negative means the home team is favoured
                         "spread_b": float(np.median(values)),
                         "open_spread_b": float(np.median(opens)) if opens else np.nan,
                         "books": len(values),
                         "providers": ",".join(sorted({str(l.get("provider")) for l in g.get("lines") or [] if l.get("spread") is not None}))})
    return pd.DataFrame(rows).drop_duplicates("src_id")
