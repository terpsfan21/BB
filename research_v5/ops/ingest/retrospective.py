"""Simulated states of past slates of this season, through the same tables and bundle writer.  Every receipt is synthetic.

Torvik's daily archive answered 410 for all six dates tried on 2026-12-25, so only the copies held here are used: the first is effective
2026-12-04 and the first slate that can have a state is 2026-12-08."""
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from research_v4.pregame import prepare_states
from . import bundle, sources as S, tables as T


def at(day, clock):
    return f"{pd.Timestamp(day).date()}T{clock}Z"


def simulate(date, schedule, box, rating, hist):
    """Bundle of one slate with synthetic clocks (everything in hand by 13:40 UTC on the day before) -> its states."""
    date = pd.Timestamp(date)
    eve, cutoff = date - T.DAY, date - 4 * T.DAY
    box = box[box.date <= cutoff].copy()
    box["received_utc"] = [at(d + T.DAY, "10:00:00") for d in box.date]
    box["final_utc"] = [min(f, r) for f, r in zip(box.final_utc, box.received_utc)]
    rating = rating[rating.rated < eve].copy()
    rating["received_utc"] = [at(d + T.DAY, "11:00:00") for d in rating.rated]
    schedule = schedule.assign(received_utc=at(eve, "12:00:00"))
    got = at(eve, "13:40:00")
    with TemporaryDirectory(prefix="v5sim") as tmp:
        store = Path(tmp) / "store"
        store.mkdir()
        if isinstance(hist, tuple):
            bundle.link(S.OPS / f"store/{hist[0]}.parquet", store / f"{hist[0]}.parquet")
        folder = bundle.seal(Path(tmp) / "bundles", {k: (v, "retrospective, synthetic clock", got) for k, v in
                                                     dict(schedule=schedule, boxes=box, ratings=rating, history=hist).items()},
                             complete_through=cutoff, expected=len(box), simulation=True, sealed=at(eve, "13:45:00"), store=store)
        return prepare_states(folder, at(eve, "14:00:00"), simulation=True)


@lru_cache(maxsize=1)
def season():
    """Current-season tables from the newest downloads on disk (downloaded first when there are none)."""
    today = S.et_day(S.now())
    fresh = not (S.RAW / "espn/scoreboard").exists()
    g, received, _ = S.torvik_schedule(refresh=False)
    e, ids = S.espn_schedule(today, refresh=fresh), S.team_ids()
    memory = T.Receipts(Path("/nonexistent"))
    done = e[e.completed & e.home_id.isin(ids) & e.away_id.isin(ids)]
    box, _, report = T.boxes(g, received, e, S.summaries(done, today, refresh=fresh)[0], ids, memory)
    rating = pd.concat([T.rating_rows(p, d, r) for d, (p, r) in T.rating_copies().items()], ignore_index=True)
    h = T.history(bundle.put)
    bundle.frozen_weights()
    return g, received, e, ids, memory, box, rating, (h["sha256"], h["rows"])


def retrospective_states(date):
    g, received, e, ids, memory, box, rating, hist = season()
    date = pd.Timestamp(date)
    s = T.schedule(g, received, e, ids, memory, date, date)
    s = s[s.scheduled]
    return simulate(date, s, box, rating, hist) if len(s) else []


def final_totals():
    """{game_id: final points of both teams, overtime included} of every finished D1 game.  Outcomes: for the final evaluation only."""
    g, _, e, ids, *_ = season()
    final = g[(g.played == 1) & g.t1_pts.notna()]
    m, _ = T.pair_up(final, e[e.completed], ids)
    total = final.set_index("muid")[["t1_pts", "t2_pts"]].sum(axis=1)
    return {i: float(total[k]) for i, k in zip(m.id, m.muid)}
