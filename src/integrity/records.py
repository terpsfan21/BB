"""Which logged prediction and which quote each forward-test record uses.

The primary V1 records are unchanged:
  spread_v1   original = the earliest eligible prediction; gameday = the latest one logged on the game's Eastern date
  totals_v1   original = the earliest prospective prediction
The threshold is applied to the selected prediction, never the other way round.

Extra records (protocol "independent-audit-1", prospective evaluation only, never merged with the primary ones):
  earliest_qualifying   the first logged prediction that meets the threshold
  latest_pretip         the last logged prediction before tip
How changes between runs are handled, in every record:
  * a record holds one prediction per game, so a game is at most one bet per record;
  * a later run that changes side, crosses the threshold or drops out never cancels, reverses or adds to an earlier
    record; it is written to `later_change` so it can be seen;
  * a game missing from a later run keeps its earlier prediction, marked NOT_RESCORED.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import grading as G
from . import quotes as IQ

ROOT = Path(__file__).resolve().parents[2]
MODELS = {"spread_v1": {"folder": "frozen/spread_v1", "threshold": 1.0, "market": "spread", "log": "spread_predictions.csv", "book": "FanDuel"},
          "totals_v1": {"folder": "frozen/v1", "threshold": 1.5, "market": "total", "log": "predictions.csv", "book": "DraftKings"}}
RECORDS = ("original", "gameday", "earliest_qualifying", "latest_pretip")
DELAYS_MIN = (5, 15, 30, 60)


def folder_hash(folder):
    """SHA-256 over the sorted (name, SHA-256) list of a frozen folder's files."""
    folder = Path(folder)
    files = sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    each = {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    return hashlib.sha256("\n".join(f"{v}  {k}" for k, v in each.items()).encode()).hexdigest(), each


def side_of(model, signal):
    th = MODELS[model]["threshold"]
    if model == "spread_v1":
        return "home" if signal >= th else "away" if signal <= -th else ""
    return "over" if signal >= th else "under" if signal <= -th else ""


def eligible(model, log):
    """Prospective rows logged strictly before a known tip, oldest first."""
    p = log[log.kind == "prospective"].copy()
    p["signal"] = pd.to_numeric(p.signal, errors="coerce")
    p["run"] = pd.to_datetime(p.run_ts_utc, utc=True, errors="coerce")
    tips = p.dropna(subset=["tip_utc"]).sort_values("run").groupby("muid").tip_utc.last()
    p["tip"] = pd.to_datetime(p.muid.map(tips), utc=True)
    ok = p.run.notna() & p.tip.notna() & p.signal.notna() & (p.run < p.tip)
    p = p[ok].sort_values(["run"], kind="stable")
    p["game_day"] = p.tip.dt.tz_convert("America/New_York").dt.date.astype(str)
    p["run_day"] = p.run.dt.tz_convert("America/New_York").dt.date.astype(str)
    p["side"] = [side_of(model, s) for s in p.signal]
    p["qualifies"] = p.side != ""
    return p


def select(model, log):
    """-> one row per game and record."""
    p = eligible(model, log)
    parts = {"original": p.drop_duplicates("muid", keep="first"),
             "gameday": p[p.run_day == p.game_day].drop_duplicates("muid", keep="last"),
             "earliest_qualifying": p[p.qualifies].drop_duplicates("muid", keep="first"),
             "latest_pretip": p.drop_duplicates("muid", keep="last")}
    last = parts["latest_pretip"].set_index("muid")
    out = []
    for name, d in parts.items():
        d = d.copy()
        d["record"] = name
        d["later_change"] = [change(r, last.loc[r.muid]) for r in d.itertuples()]
        out.append(d)
    return pd.concat(out, ignore_index=True)


def change(row, last):
    if last.run_ts_utc == row.run_ts_utc:
        return "NOT_RESCORED"
    if row.qualifies and last.qualifies:
        return "SIDE_CHANGED" if row.side != last.side else "UNCHANGED"
    if row.qualifies:
        return "NO_LONGER_QUALIFIES"
    return "NOW_QUALIFIES" if last.qualifies else "UNCHANGED"


def own_line(market, side, point):
    """The backed side's number from a home-oriented quote."""
    if point is None:
        return None
    return -float(point) if market == "spread" and side == "away" else float(point)


def own_price(market, side, q):
    return float(q.price1) if side in ("home", "over") else float(q.price2)


def quote_fields(prefix, market, side, q):
    if q is None:
        return {f"{prefix}_{k}": None for k in ("line", "price", "other_price", "seen_utc", "status", "reasons", "flags", "raw")}
    return {f"{prefix}_line": own_line(market, side, q.point), f"{prefix}_price": own_price(market, side, q),
            f"{prefix}_other_price": float(q.price2 if side in ("home", "over") else q.price1), f"{prefix}_seen_utc": q.obs_ts_utc,
            f"{prefix}_status": q.status, f"{prefix}_reasons": q.reasons, f"{prefix}_flags": q["flags"], f"{prefix}_raw": f"{q.raw_file}#{q.raw_row}"}


def attach(model, chosen, quotes_by_game, finals, book=None):
    """Quotes and independent grades for selected predictions.  Lines: original quote (whatever its status), verified entry,
    fixed delays after the verified entry was seen, and the last verified quote before tip."""
    cfg = MODELS[model]
    market, book = cfg["market"], book or cfg["book"]
    rows = []
    for r in chosen[chosen.qualifies].itertuples():
        away, home = finals.get(r.muid, (None, None))
        row = {"model": model, "record": r.record, "gid": r.muid, "event_id": IQ.event_id(r.espn_id, r.muid), "game_date": r.game_day,
               "away": r.team1_away, "home": r.team2_home, "neutral": r.neutral, "tip_utc": r.tip.strftime("%Y-%m-%dT%H:%M:%SZ"), "logged_utc": r.run_ts_utc,
               "ratings_snapshot": r.ratings_snapshot, "signal": round(r.signal, 3), "side": r.side,
               "pick": {"home": r.team2_home, "away": r.team1_away, "over": "Over", "under": "Under"}[r.side], "book": book,
               "later_change": r.later_change, "away_pts": away, "home_pts": home}
        q = quotes_by_game.get((r.muid, book))
        entry = IQ.select_entry(q, r.run, r.tip) if q is not None else {"original": None, "verified": None, "basis": "NO_QUOTE"}
        row["entry_basis"] = entry["basis"]
        lines = {"first_seen": entry["original"], "entry": entry["verified"], "close": IQ.select_close(q, r.run, r.tip) if q is not None else None}
        for d in DELAYS_MIN:
            lines[f"delay{d}"] = IQ.quote_at(q, entry["verified"].ts + pd.Timedelta(minutes=d), r.tip) if entry["verified"] is not None else None
        for k, one in lines.items():
            row.update(quote_fields(k, market, r.side, one))
            row[f"{k}_outcome"], row[f"{k}_profit"] = G.grade(market, r.side, row[f"{k}_line"], row[f"{k}_price"], away, home)
        rows.append(row)
    return pd.DataFrame(rows)


def by_game(v, market):
    d = v[(v.market == market) & v.gid.notna()]
    return {k: g.sort_values("ts") for k, g in d.groupby(["gid", "book"], sort=False)}


def espn_totals(lines_csv, pred, v=None):
    """DraftKings pregame totals from the ESPN log, in the validated-quote layout, keyed by (gid, 'DraftKings').
    A missing price is filled only from a DraftKings quote for the same number in the PropLine archive within 10 minutes,
    and the row says so."""
    ln = pd.read_csv(lines_csv, dtype={"espn_id": str})
    ln["raw_row"] = np.arange(2, len(ln) + 2)
    ln = ln[(ln.observed == "pre_tip") & ln.provider.isin(["DraftKings", "Draft Kings"])]
    e2g = pred.dropna(subset=["espn_id"]).drop_duplicates("espn_id", keep="last").set_index("espn_id").muid
    tips = pred.dropna(subset=["tip_utc"]).drop_duplicates("muid", keep="last").set_index("muid").tip_utc
    q = pd.DataFrame({"gid": ln.espn_id.map(e2g), "ts": pd.to_datetime(ln.obs_ts_utc, utc=True), "obs_ts_utc": ln.obs_ts_utc, "point": ln.total,
                      "price1": ln.over_odds, "price2": ln.under_odds, "raw_file": "lines.csv", "raw_row": ln.raw_row, "book": "DraftKings", "market": "total"})
    q = q[q.gid.notna()].copy()
    q["tip"] = pd.to_datetime(q.gid.map(tips), utc=True)
    q["status"], q["reasons"], q["flags"] = IQ.VALID, "", ""
    after = q.ts >= q.tip
    q.loc[after, ["status", "reasons"]] = [IQ.INVALID, "AFTER_TIP"]
    miss = (q.price1.isna() | q.price2.isna()) & ~after
    pl = v[(v.market == "total") & (v.book == "DraftKings") & (v.status == IQ.VALID)] if v is not None else None
    for i in q.index[miss]:
        r = q.loc[i]
        hit = pl[(pl.gid == r.gid) & (pl.point == r.point) & ((pl.ts - r.ts).abs() <= pd.Timedelta(minutes=10))] if pl is not None else []
        if len(hit):
            h = hit.iloc[(hit.ts - r.ts).abs().argmin()]
            known = [(a, b) for a, b in ((r.price1, h.price1), (r.price2, h.price2)) if pd.notna(a)]
            if all(a == b for a, b in known):
                q.loc[i, ["price1", "price2", "flags"]] = [h.price1, h.price2, f"PRICE_FROM_PROPLINE {h.raw_file}#{h.raw_row} seen {h.obs_ts_utc}"]
                continue
        q.loc[i, ["status", "reasons"]] = [IQ.INVALID, "PRICE_MISSING_OR_IMPOSSIBLE"]
    return {k: g.sort_values("ts") for k, g in q.groupby(["gid", "book"], sort=False)}, q


# ----------------------------------------------------------------------------- append-only store
def row_hash(previous, payload):
    return hashlib.sha256((previous + json.dumps(payload, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()


class AppendOnly:
    """A JSON-lines file in which every row carries a hash of itself and the row before it.
    Rows are only ever added; `verify` finds any edit, deletion or reordering."""

    def __init__(self, path, key):
        self.path, self.key = Path(path), key

    def rows(self):
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def append(self, new):
        """Adds rows whose key is not stored yet; returns how many were added.  A stored key is never rewritten."""
        old = self.rows()
        seen, prev = {r[self.key] for r in old}, (old[-1]["row_hash"] if old else "")
        lines = []
        for r in new:
            if r[self.key] in seen:
                continue
            prev = row_hash(prev, r)
            lines.append(json.dumps({**r, "row_hash": prev}, sort_keys=True, separators=(",", ":")))
            seen.add(r[self.key])
        if lines:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        return len(lines)

    def verify(self):
        """-> list of problems; empty means the chain is intact."""
        prev, bad = "", []
        for i, r in enumerate(self.rows(), 1):
            got = r.pop("row_hash", None)
            want = row_hash(prev, r)
            if got != want:
                bad.append(f"row {i} ({r.get(self.key)}): stored hash does not match its contents")
            prev = got or ""
        return bad


def prediction_id(model, event, run_ts, model_hash):
    return hashlib.sha256(f"{model}|{event}|{run_ts}|{model_hash}".encode()).hexdigest()[:20]


def feature_hash(values):
    """Stable hash of a feature vector rounded to 10 significant digits."""
    text = ",".join(f"{k}={'nan' if v is None or v != v else format(float(v), '.10g')}" for k, v in sorted(values.items()))
    return hashlib.sha256(text.encode()).hexdigest()[:24]
