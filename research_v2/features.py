"""Pregame, symmetric, D1-only features. No roster, slate normalization or market outcomes."""
import numpy as np
import pandas as pd

BOX = "fgm fga tpm tpa ftm fta oreb dreb ast stl blk to pf pts".split()
RATINGS = [f"t{i}_tm_{k}" for i in [1, 2] for k in ["adjt", "adjoe", "adjde"]]
# Round basketball priors (per team per game) for day one. No full-sample estimates.
BASE = dict(fgm=25, fga=58, tpm=7, tpa=21, ftm=14, fta=20, oreb=10, dreb=25,
            ast=13, stl=6, blk=3, to=13, pf=18, pts=71, pace=69, poss=69)
KEY = ["season", "muid"]


def unique(d, key=KEY):
    if d[key].isna().any().any() or d.duplicated(key).any():
        raise ValueError(f"Null or duplicated game key {key}")


def prior_sums(long, columns, by):
    """Daily reduction, then strictly lagged within each season/group."""
    keys = by + ["date"]
    daily = long.groupby(keys, sort=True)[columns].sum()
    levels = list(range(len(by)))
    cum = daily.groupby(level=levels).cumsum()
    lag = cum.groupby(level=levels).shift(1, fill_value=0)
    return long[keys].join(lag, on=keys, validate="many_to_one")[columns].astype(float)


def rates(g):
    """Rows with partial or inconsistent boxes remain scoreable but never update either team."""
    unique(g)
    if g[["team1", "team2", "date"]].isna().any().any() or (g.team1 == g.team2).any():
        raise ValueError("Missing game identity or duplicate team")
    teams = []
    valid = g.overtimes.between(0, 10)
    for i in (1, 2):
        d = g[[f"t{i}_{k}" for k in BOX]].astype(float).copy()
        d.columns = BOX
        valid &= (np.isfinite(d).all(axis=1) & (d >= 0).all(axis=1) &
                  (d.pts == 2*d.fgm + d.tpm + d.ftm) & (d.fgm <= d.fga) &
                  (d.ftm <= d.fta) & (d.tpm <= d.tpa) & (d.tpm <= d.fgm) &
                  (d.tpa <= d.fga) & (d.fgm-d.tpm <= d.fga-d.tpa) & (d.dreb <= 55))
        teams.append(d)
    poss = sum(t.fga + .475*t.fta - t.oreb + t.to for t in teams)/2
    pace = poss*40/(40+5*g.overtimes)
    valid &= pace.between(40, 110)
    sides = []
    for i in (0, 1):
        t = pd.concat([teams[i], teams[1-i].add_prefix("opp_")], axis=1)
        t["poss"], t["pace"], t["n"] = poss, pace, 1.
        columns = t.columns.tolist()
        t.loc[~valid, columns] = 0.
        t["team"], t["date"], t["season"] = g[f"team{i+1}"], g.date, g.season
        sides.append(t)
    long = pd.concat(sides, ignore_index=True)
    sums = prior_sums(long, columns, ["season", "team"])
    league = prior_sums(long, columns, ["season"])
    # Daily empirical Bayes priors, anchored by 500 team games to avoid opening-day noise.
    base = pd.Series({k: BASE[k.removeprefix("opp_")] for k in columns if k != "n"})
    lg = (league[base.index]+500*base).div(league.n+500, axis=0)
    gp = sums.n
    x = (sums[base.index]+5*lg).div(gp+5, axis=0)

    def ratios(a):
        return pd.DataFrame(dict(
            off3=a.tpm/a.tpa, off2=(a.fgm-a.tpm)/(a.fga-a.tpa),
            threes=a.tpa/a.fga, ftr=a.fta/a.fga, offensive_reb=a.oreb/(a.oreb+a.opp_dreb),
            turnovers=a.to/a.poss, ft=a.ftm/a.fta, assists=a.ast/a.fgm,
            defense3=a.opp_tpm/a.opp_tpa, allow3=a.opp_tpa/a.opp_fga,
            allow_ft=a.opp_fta/a.opp_fga, allow_reb=a.opp_oreb/(a.opp_oreb+a.dreb),
            forced=a.opp_to/a.poss, steals=a.stl/a.poss, blocks=a.blk/a.opp_fga,
            foul=a.pf/a.poss, pace=a.pace, points=a.pts, allowed=a.opp_pts))
    r = ratios(x) - ratios(lg)
    r["gp"] = gp
    a, b = (part.reset_index(drop=True) for part in (r.iloc[:len(g)], r.iloc[len(g):]))
    return a, b, lg.iloc[:len(g)].reset_index(drop=True), valid


def design(frame):
    g = frame.reset_index(drop=True).copy()
    g["date"] = pd.to_datetime(g.date).dt.normalize()
    for side in ("t1", "t2"):
        mask = g[f"{side}_tm_adjt"].notna()
        snapshot = pd.to_datetime(g[f"{side}_tm_asof"])
        if (mask & snapshot.ne(g.date - pd.Timedelta(days=1))).any():
            raise ValueError(f"Expected yesterday's rating snapshot for {side}")
    a, b, lg, valid = rates(g)
    x = (a + b).drop(columns="gp")
    x["early"] = np.exp(-np.minimum(a.gp, b.gp)/6)
    x["neutral"] = g.neutral.astype(float)
    x["three_gap"] = (a.threes-b.threes).abs()
    for off, opp in [("threes","allow3"), ("ftr","allow_ft"), ("offensive_reb","allow_reb"),
                     ("turnovers","forced")]:
        x[f"match_{off}"] = a[off]*b[opp]+b[off]*a[opp]
    t, u, o, p, d, e = [g[c].astype(float) for c in
                        ["t1_tm_adjt","t2_tm_adjt","t1_tm_adjoe","t2_tm_adjoe",
                         "t1_tm_adjde","t2_tm_adjde"]]
    x["tempo_gap"] = (t-u).abs()
    x["tempo"] = t+u-2*lg.pace
    x["tempo_interaction"] = (t-lg.pace)*(u-lg.pace)
    x["strength_gap"] = (o-d-p+e).abs()
    x["strength"] = o+p-d-e
    x["efficiency"] = o+p+d+e-400*lg.pts/lg.poss
    x["league_total"] = 2*lg.pts
    return x, valid


def movement_design(x, line):
    """Opening number relative to the league and to the matchup, never the closing line."""
    out = x.copy()
    out["opener"] = line
    out["pace_adjusted_gap"] = line - x.league_total - 2.05*x.tempo - .69*x.efficiency
    return out

