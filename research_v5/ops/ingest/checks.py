"""Engineering checks on private data.  Not part of the hourly run.

    python -m research_v5.ops.ingest.checks parity [--archive /path/to/worktree/with/work3] [--date 2026-02-07 ...]
    python -m research_v5.ops.ingest.checks forecasts [--archive ...]
    python -m research_v5.ops.ingest.checks semantics"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.features import BOX

from . import sources as S, tables as T
from .retrospective import retrospective_states, season, simulate


def parity(archive, dates):
    """Past 2026 slates through this package's bundle writer, compared with V3's archived matrices by replay's own method."""
    from research_v3.basket import early
    from research_v3.openers import data
    from research_v4.pregame import replay
    replay.ROOT = Path(archive)                                     # read only: base.parquet, x.parquet, extra.parquet
    g = data.raw()
    out = []
    for date in dates:
        day = pd.Timestamp(date)
        replay.DAY = day
        replay.OBS = f"{(day - T.DAY).date()}T14:01:00+00:00"
        now = g[(g.season == 2026) & (g.date < day)]
        box = now.assign(final_utc=[f"{(d + T.DAY).date()}T03:00:00Z" for d in now.date], received_utc=None)
        rating = pd.concat([now[["season", f"team{i}", f"t{i}_tm_asof", *[f"t{i}_tm_{k}" for k in early.FEATURES]]].set_axis(
            ["season", "team", "rated", *early.FEATURES], axis=1) for i in (1, 2)], ignore_index=True)
        s = g[g.date == day].copy()
        s["game_id"] = s.espn_id.fillna("archive:" + s.muid).astype(str)
        s["tip_utc"] = f"{(day + T.DAY).date()}T00:00:00+00:00"
        states = simulate(day, s, box, rating, g[g.season.lt(2026)][T.HISTORY])
        ready = {a["game_id"]: a for a in states if a["status"] == "ready"}
        r = replay.reference(g, s, ready)
        out.append(dict(date=date, scheduled=len(s), ready=len(ready), compared=r.game_id.nunique(), checks=len(r),
                        reasons=str(pd.Series([a["reason"] for a in states if a["reason"]]).value_counts().to_dict()), **r.filter(regex="error").max().to_dict()))
    out = pd.DataFrame(out)
    print(out.T.to_string())
    worst = out.filter(regex="error").max().max()
    assert len(out) and out.checks.min() > 0 and worst < 1e-9, worst
    print(f"parity ok, largest difference {worst:.3g}")


def forecasts(archive):
    """V3's archived December 2026 basketball forecasts (V3A) against this package's states of the same games and ratings vintage."""
    a = pd.read_csv(Path(archive) / "work3/basket/forecast_updates.csv", dtype={"espn_id": str}).drop_duplicates(["espn_id", "ratings_date"], keep="last")
    a["date"] = pd.to_datetime(a.tip, utc=True).dt.tz_convert(S.EAST).dt.date.astype(str)
    rows = []
    for date in sorted(d for d in a.date.unique() if d >= "2026-12-08"):
        for s in retrospective_states(date):
            if s["status"] == "ready":
                rated = {r["rated"] for r in s["ratings"]}
                rows.append(dict(espn_id=s["game_id"], ratings_date=max(rated), one=len(rated) == 1, ours=s["pre_model"], date=date))
    r = pd.DataFrame(rows)
    z = r.merge(a.drop(columns="date"), on=["espn_id", "ratings_date"])
    gap = (z.ours - z.v3a).abs()
    print(f"archived V3A forecasts: {a.espn_id.nunique()} games; ready states {len(r)}; same game and vintage {len(z)} on {z.date.nunique()} dates; "
          f"equal within 1e-9: {(gap < 1e-9).sum()}; largest difference {gap.max():.3g}")
    print(z.assign(gap=gap)[gap >= 1e-9][["date", "espn_id", "ratings_date", "ours", "v3a", "gap"]].to_string(index=False) if (gap >= 1e-9).any() else "no differences")


def espn_box(s, team):
    b = (s.get("box") or {}).get(team) or {}
    pair = lambda k: [float(v) for v in str(b.get(k) or "nan-nan").split("-")]
    (fgm, fga), (tpm, tpa), (ftm, fta) = (pair(k) for k in ("fieldGoalsMade-fieldGoalsAttempted", "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
                                                          "freeThrowsMade-freeThrowsAttempted"))
    one = lambda k: float(b.get(k) or "nan")
    return dict(fgm=fgm, fga=fga, tpm=tpm, tpa=tpa, ftm=ftm, fta=fta, oreb=one("offensiveRebounds"), dreb=one("defensiveRebounds"), ast=one("assists"),
                stl=one("steals"), blk=one("blocks"), to=one("totalTurnovers"), pf=one("fouls"), to_player=one("turnovers"), to_team=one("teamTurnovers"))


def semantics():
    """Torvik's 2027 rows against ESPN's team totals for the same games, and against last season's training rows."""
    g, _, e, ids, _, box, _, _ = season()
    final = g[(g.played == 1) & g.t1_pts.notna()]
    m, _ = T.pair_up(final, e[e.completed], ids)
    done = e[e.id.isin(m.id)]
    s = S.summaries(done, S.et_day(S.now()), refresh=False)[0]
    ev, t = e.set_index("id"), final.set_index("muid")
    rows = []
    for i, k in zip(m.id, m.muid):
        x, r = ev.loc[i], t.loc[k]
        flip = ids[x.away_id] != r.team1
        for j, team in ((1, x.home_id if flip else x.away_id), (2, x.away_id if flip else x.home_id)):
            rows.append(dict(muid=k, team=r[f"team{j}"], **{c: r[f"t{j}_{c}"] for c in BOX}, **{"e_" + c: v for c, v in espn_box(s.get(i, {}), team).items()}))
    d = pd.DataFrame(rows)
    out = []
    for c in [c for c in BOX if c != "pts"]:
        z = d[c] - d["e_" + c]
        out.append(dict(stat=c, team_games=int(z.notna().sum()), equal=float((z[z.notna()] == 0).mean()), differ=int((z.dropna() != 0).sum()),
                        mean_difference=z.mean(), largest=z.abs().max()))
    print(pd.DataFrame(out).round(5).to_string(index=False))
    print("turnovers: Torvik equals ESPN total", round((d.to == d.e_to).mean(), 5), "| equals total + team", round((d.to == d.e_to + d.e_to_team).mean(), 5),
          "| equals player", round((d.to == d.e_to_player).mean(), 5), "| ESPN total differs from player in", int((d.e_to != d.e_to_player).sum()), "team games")
    poss = lambda f: sum(f[f"t{i}_fga"] + .475 * f[f"t{i}_fta"] - f[f"t{i}_oreb"] + f[f"t{i}_to"] for i in (1, 2)) / 2
    old = pd.read_parquet(S.ROOT / "data/processed/games.parquet")
    old = old[old.season.eq(2026) & old.date.lt("2025-12-25")]
    for name, f in (("2027 rows", final), ("2026 training rows to 24 Dec", old)):
        gap = (f.poss - poss(f)).abs()
        print(f"{name}: {len(f)} games, Torvik possessions minus the formula: largest {gap.max():.4g}, over 0.01 in {int((gap > .01).sum())}")
    z = pd.DataFrame({k: pd.concat([f[f"t{i}_{c}"] for i in (1, 2)]).mean() for k, f in (("y2027", final), ("y2026", old))} | {"stat": c} for c in BOX)
    print(z.set_index("stat").round(2).T.to_string())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("what", choices=["parity", "forecasts", "semantics"])
    p.add_argument("--archive", default=str(S.ROOT))
    p.add_argument("--date", nargs="*", default=["2026-02-07", "2025-12-20", "2026-01-15"])
    a = p.parse_args()
    dict(parity=lambda: parity(a.archive, a.date), forecasts=lambda: forecasts(a.archive), semantics=semantics)[a.what]()
