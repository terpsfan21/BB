"""Replay the whole private quote archive offline through the shared selection and ledger code.
Reads data/forward (current main-tree copy) and data/raw/propline; writes only private audit files.
Run: python3 audit/forward_replay.py [as_of_utc]"""
import glob
import hashlib
import json
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src"); sys.path.insert(0, "audit")
import spread_forward as SF
from common import PRIV

MAIN = Path("/home/user/BB")
FWD = MAIN / "data/forward"
PL = MAIN / "data/raw/propline"


def load_predictions():
    return pd.read_csv(FWD / "spread_predictions.csv", dtype=str, keep_default_na=False).to_dict("records")


def verified_snapshots():
    rs = pd.read_csv(FWD / "ratings_sources.csv", dtype=str)
    return set(rs[rs.source.str.startswith("current_copy")].ratings_snapshot)


def schedule():
    d = pd.read_csv(MAIN / "data/raw/torvik/sked/2027.csv", header=None, low_memory=False)
    g = pd.DataFrame({"gid": d[0], "date": pd.to_datetime(d[1], format="%m/%d/%y").dt.strftime("%Y-%m-%d"), "gtype": d[6],
                      "away": d[8], "home": d[14], "played": d[23], "away_pts": d[27], "home_pts": d[28]})
    return g


def archive(days=None):
    """Every FanDuel spread poll in the archive (or only the newest `days` daily files, to mimic the hub's window)."""
    shards = sorted(glob.glob(str(PL / "daily/*.csv.gz")))
    if days is not None:
        shards = shards[-days:] if days else []
    frames = []
    for p in ([str(PL / "quotes.csv")] if days is None else []) + shards:
        try:
            f = pd.read_csv(p)
        except EOFError:
            continue
        frames.append(f[(f.book == "FanDuel") & (f.market == "spread")])
    return pd.concat(frames, ignore_index=True).drop_duplicates(["obs_ts_utc", "pl_event"])


def quotes_by_game(pq, sk, aliases=SF.FEED_ALIASES):
    ev = pq.drop_duplicates("pl_event")[["pl_event", "away", "home", "commence_utc"]].itertuples(index=False, name=None)
    sched = sk[sk.date >= "2026-12-01"][["gid", "date", "away", "home"]].itertuples(index=False, name=None)
    m = SF.match_events(list(ev), list(sched), aliases)
    out, unmatched = {}, 0
    for r in pq.itertuples():
        gid, swap = m[r.pl_event]
        if gid is None:
            unmatched += 1
            continue
        pt, p1, p2 = r.point, r.price1, r.price2
        if swap:
            pt, p1, p2 = -pt, p2, p1
        out.setdefault(gid, []).append({"ts": SF.parse_ts(r.obs_ts_utc), "pt": pt, "p1": p1, "p2": p2,
                                        "book_ts": SF.parse_ts(str(r.book_ts_utc)[:19] + "Z") if isinstance(r.book_ts_utc, str) else None})
    return out, unmatched, m


def scores(sk):
    done = sk[(sk.played == 1) & sk.away_pts.notna() & (sk.gtype != 99)]
    return {r.gid: (int(r.away_pts), int(r.home_pts)) for r in done.itertuples()}


if __name__ == "__main__":
    as_of = sys.argv[1] if len(sys.argv) > 1 else "2026-12-16T08:00:00Z"
    preds, sk = load_predictions(), schedule()
    games, quarantined = SF.select(preds, as_of, verified_snapshots())
    pq = archive()
    hubrule, _, m0 = quotes_by_game(pq, sk, {})
    hpath = PRIV / "forward/spread_v1_ledger_replay_hub_matching.csv"
    if hpath.exists():
        hpath.unlink()
    hub_cards = SF.scorecards(SF.update_ledger(hpath, games, hubrule, scores(sk), as_of)[0])
    quotes, unmatched, m1 = quotes_by_game(pq, sk)
    path = PRIV / "forward/spread_v1_ledger_replay.csv"
    if path.exists():
        path.unlink()
    ledger, notes = SF.update_ledger(path, games, quotes, scores(sk), as_of)
    cards = SF.scorecards(ledger)
    # the hub's rolling window: rebuild from scratch with only the newest daily files, and separately
    # update the full ledger with only those files.  The first loses games; the second must not change.
    window = {}
    for days in (7, 3, 1):
        short, _, _ = quotes_by_game(archive(days), sk)
        wpath = PRIV / f"forward/_window_{days}.csv"
        if wpath.exists():
            wpath.unlink()
        rebuilt = SF.scorecards(SF.update_ledger(wpath, games, short, scores(sk), as_of)[0])
        import shutil
        kpath = PRIV / f"forward/_kept_{days}.csv"
        shutil.copy(path, kpath)
        kept = SF.scorecards(SF.update_ledger(kpath, games, short, scores(sk), "2026-12-16T09:00:00Z")[0])
        window[days] = {"rebuilt_from_scratch": [(c["record"], c["line"], c["settled"], c["wins"], c["losses"], c["units"]) for c in rebuilt],
                        "ledger_then_short_window": [(c["record"], c["line"], c["settled"], c["wins"], c["losses"], c["units"]) for c in kept],
                        "ledger_unchanged": [(c["settled"], c["wins"], c["losses"], c["units"]) for c in kept] == [(c["settled"], c["wins"], c["losses"], c["units"]) for c in cards]}
    week = {g: v for g, v in games.items() if "2026-12-09" <= v["game_date_et"] <= "2026-12-15"}
    allp = [p for p in preds if p["kind"] == "prospective" and p["run_ts_utc"] <= "2026-12-15T23:59:59Z"]
    # regression check: predictions logged Dec 9-15 (before sportsbook filters)
    g15, q15 = SF.select(preds, "2026-12-15T23:59:59Z", verified_snapshots())
    orig_q = sum(SF.qualifies(v["original"]) for v in g15.values())
    late_q = sum(SF.qualifies(v["latest"]) for v in g15.values())
    changed = sum(SF.qualifies(v["original"]) != SF.qualifies(v["latest"]) for v in g15.values() if v["original"])
    clem = g15.get("ClemsonSouth Carolina12-15")
    out = {"as_of": as_of, "inputs": {p.name: hashlib.sha256(open(p, "rb").read()).hexdigest()[:16] for p in (FWD / "spread_predictions.csv", FWD / "ratings_sources.csv")},
           "archive": {"fanduel_spread_polls": int(len(pq)), "first": pq.obs_ts_utc.min(), "last": pq.obs_ts_utc.max(), "events": int(pq.pl_event.nunique()),
                       "rows_unmatched_to_schedule": unmatched, "games_with_quotes": len(quotes)},
           "regression": {"unique_prospective_games": len({p["muid"] for p in allp}), "games_selected": len(g15), "original_qualifying": orig_q,
                          "latest_qualifying": late_q, "qualification_changes": changed,
                          "clemson_south_carolina": None if not clem else {"original": clem["original"]["signal"], "original_qualifies": SF.qualifies(clem["original"]),
                                                                              "latest": clem["latest"]["signal"], "latest_qualifies": SF.qualifies(clem["latest"]),
                                                                              "gameday": clem["gameday"] and clem["gameday"]["signal"]}},
           "quarantined": len(quarantined), "quarantine_reasons": pd.Series([q["reason"] for q in quarantined]).value_counts().to_dict() if quarantined else {},
           "games": len(games), "with_gameday": sum(v["gameday"] is not None for v in games.values()),
           "with_first_gameday": sum(v["first_gameday"] is not None for v in games.values()),
           "previews": sum(v["preview"] is not None for v in games.values()),
           "changes": {k: sum(SF.changes(v)[k] for v in games.values()) for k in ("changed", "entered", "left", "side_switched")},
           "scorecards": cards, "scorecards_hub_matching": hub_cards, "window_test": window,
           "feed_events": {"total": len(m1), "unmatched_hub_rule": sum(v[0] is None for v in m0.values()), "unmatched_with_aliases": sum(v[0] is None for v in m1.values())},
           "notes": notes}
    json.dump(out, open(PRIV / "forward/replay_results.json", "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in out.items() if k not in ("scorecards", "scorecards_hub_matching")}, default=str))
    for c in cards:
        print(c)
