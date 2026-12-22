"""Rebuild model inputs that were never saved, and prove each row.

    python src/rebuild_inputs.py

Sources: ESPN box scores (box_scores.csv), Torvik ratings copies (ratings_current/, rating_history.csv) and the totals inputs that
were logged.  Nothing is estimated:
  1. season-to-date rates come from box scores of games played before the run, through the frozen feature code;
  2. where a logged totals input exists for the same game and run, it gives the exact sum of the two teams' rates.  A team
     whose sums match is confirmed; one that differs (ESPN and Torvik disagree on a stat) is solved from a confirmed
     opponent, or as the only whole-number box-score change that reproduces the logged sum;
  3. returning minutes and new coaches are solved the same way, from logged pairs;
  4. the frozen model is run on the result.  A row is EXACT only when it gives the signal logged at the time, to the last
     logged digit (0.001).  Everything else is NOT_VERIFIED and is not used by model_dataset.py.

Writes data/forward/rebuilt_inputs_{spread,totals}.csv (standardized like the logged inputs) for prospective rows without logged inputs."""
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
for p in ("src", "frozen/v1", "frozen/spread_v1"):
    sys.path.insert(0, str(ROOT / p))
import build_dataset as B      # noqa: E402
import features as FZ          # noqa: E402
import spread_features as SF   # noqa: E402

FWD = ROOT / "data/forward"
ET = "America/New_York"
T, S = (json.loads((ROOT / f"frozen/{v}/model.json").read_text()) for v in ("v1", "spread_v1"))
MEAN, K = pd.Series(T["league_means_per_game"]), T["shrink_K"]
NEW_TO_D1 = {"2697": "West Florida"}                                # rated by Torvik, but never scored: it has no last season
TOL = 0.00051                                                       # signals were logged to three decimals
SUM = {**{f"o_{k}": f"shot_{k}" for k in ("3par", "ftr", "orb", "tov", "ast", "3p_pct", "2p_pct", "ft_pct")},
       **{f"d_{k}": f"opp_{k}" for k in ("3par", "3p_pct", "ftr", "tov", "orb", "stl", "blk", "foul")}}
# each rate after a whole-number change i in the count it is built on (s = season sums plus the frozen prior)
CHANGE = {"o_3par": lambda s, i: (s.tpa + i) / s.fga, "o_ftr": lambda s, i: (s.fta + i) / s.fga, "o_orb": lambda s, i: (s.oreb + i) / (s.oreb + i + s.o_dreb),
          "o_tov": lambda s, i: (s.to + i) / (s.poss + i / 2), "o_ast": lambda s, i: (s.ast + i) / s.fgm, "o_3p_pct": lambda s, i: (s.tpm + i) / s.tpa,
          "o_2p_pct": lambda s, i: (s.fgm + i - s.tpm) / (s.fga - s.tpa), "o_ft_pct": lambda s, i: (s.ftm + i) / s.fta, "d_3par": lambda s, i: (s.o_tpa + i) / s.o_fga,
          "d_3p_pct": lambda s, i: (s.o_tpm + i) / s.o_tpa, "d_ftr": lambda s, i: (s.o_fta + i) / s.o_fga, "d_tov": lambda s, i: (s.o_to + i) / (s.poss + i / 2),
          "d_orb": lambda s, i: (s.o_oreb + i) / (s.o_oreb + i + s.dreb), "d_stl": lambda s, i: (s.stl + i) / s.poss, "d_blk": lambda s, i: (s.blk + i) / s.o_fga,
          "d_foul": lambda s, i: (s.pf + i) / s.poss}
SPAN = np.arange(-6, 7)


def eastern_day(run):
    return pd.Timestamp(run).tz_convert(ET).tz_localize(None).normalize()


# ----------------------------------------------------------------------------- sources
def games(fwd=FWD):
    """Played games in Torvik's layout.  Possessions = FGA - OREB + TO + 0.475 FTA, averaged over both teams (Torvik's own formula)."""
    b = pd.read_csv(fwd / "box_scores.csv", dtype={"espn_id": str, "team_id": str, "opp_id": str}).drop_duplicates(["espn_id", "team_id"], keep="last")
    b["to"] = b.to_total
    m = pd.read_csv(ROOT / "data/processed/team_map.csv", dtype=str)
    name = {**dict(zip(m.espn_team_id, m.team)), **NEW_TO_D1}
    a, h = (b[b.home_away == w].set_index("espn_id") for w in ("away", "home"))
    h = h.reindex(a.index)
    g = pd.DataFrame({"season": 2027, "muid": a.index, "date": pd.to_datetime(a.date), "team1": a.team_id.map(lambda i: name.get(i, "x" + i)), "team2": h.team_id.map(lambda i: name.get(i, f"x{i}"))})
    for s, x in (("t1", a), ("t2", h)):
        for c in FZ.BOX:
            g[f"{s}_{c}"] = x[c]
    p = lambda x: x.fga - x.oreb + x.to + .475 * x.fta
    g["poss"] = (p(a) + p(h)) / 2
    g["poss_40"] = g.poss * 40 / (40 + 5 * (a.periods - 2))
    return g.reset_index(drop=True)


def tempos(fwd=FWD):
    """snapshot date -> {team: adjusted tempo}."""
    out = {}
    p = fwd / "rating_history.csv"
    if p.exists():
        for d, x in pd.read_csv(p).groupby("snapshot"):
            out[d] = dict(zip(x.team, x.adjt))
    for f in sorted((fwd / "ratings_current").glob("*.json.gz")):
        d = str((pd.Timestamp(f.name[:8]) - pd.Timedelta(days=1)).date())
        out.setdefault(d, {B.TM_ALIAS.get(r[1], r[1]): float(r[44]) for r in json.load(gzip.open(f))})
    return out


def logged(fwd=FWD):
    """(all prospective totals rows, the ones whose inputs were logged, in natural units)."""
    p = pd.read_csv(fwd / "predictions.csv", dtype=str)
    p = p[p.kind == "prospective"].drop_duplicates(["muid", "run_ts_utc"])
    i = pd.read_csv(fwd / "prediction_inputs.csv")
    i = i[i.kind == "prospective"].drop_duplicates(["muid", "run_ts_utc"])
    f = T["features"]
    raw = i[["muid", "run_ts_utc"]].join(i[f] * pd.Series(T["sd"]) + pd.Series(T["mean"]))
    return p, raw


# ----------------------------------------------------------------------------- team values
def rates(g, rows):
    """Season-to-date rates for each (muid, run) from games played before the run's Eastern day."""
    out = []
    for run, r in rows.groupby("run_ts_utc"):
        up = pd.DataFrame({"season": 2027, "muid": "P" + r.muid.values, "date": pd.to_datetime(r.game_date.values), "team1": r.team1_away.values, "team2": r.team2_home.values})
        z = pd.concat([g[g.date < eastern_day(run)], up], ignore_index=True)
        st = FZ.style_features(z, T["league_means_per_game"], K)
        st = st[st.muid.str.startswith("P")]
        out.append(st.assign(muid=st.muid.str[1:], run_ts_utc=run))
    return pd.concat(out).drop(columns="season")


def season_sums(g, runs):
    parts = []
    for me, o in (("t1", "t2"), ("t2", "t1")):
        x = pd.DataFrame({"date": g.date, "team": g["team1" if me == "t1" else "team2"], "poss": g.poss})
        for c in FZ.BOX:
            x[c], x["o_" + c] = g[f"{me}_{c}"], g[f"{o}_{c}"]
        parts.append(x)
    x = pd.concat(parts)
    return {r: x[x.date < eastern_day(r)].drop(columns="date").groupby("team").sum() for r in runs}


def solve_rates(d, g):
    """Corrects the rebuilt rates in place where logged sums show a difference.  -> number of rates left unsolved per row."""
    A, H, g1, g2 = d.team1_away.values, d.team2_home.values, d.gp1.values, d.gp2.values
    has = d.shot_3par.notna().values
    left, ss = np.zeros(len(d), int), season_sums(g, d.run_ts_utc.unique())
    known = {}
    for k, name in SUM.items():
        a, h = d[f"t1_s_{k}"].to_numpy(copy=True), d[f"t2_s_{k}"].to_numpy(copy=True)
        e = d[name].values - a - h
        ok = has & (np.abs(e) < 1e-6)
        clean, err = {}, {}
        for i in np.flatnonzero(ok):
            for t, n in ((A[i], g1[i]), (H[i], g2[i])):
                clean[t] = max(clean.get(t, -1), n)               # right after n games means right after every earlier one
        look = lambda t, n: 0.0 if clean.get(t, -1) >= n else err.get((t, n))
        todo = np.flatnonzero(has & ~ok)
        before = -1
        while len(err) != before:
            before = len(err)
            for i in todo:
                x, y = look(A[i], g1[i]), look(H[i], g2[i])
                if x is not None and y is None:
                    err[(H[i], g2[i])] = e[i] - x
                elif y is not None and x is None:
                    err[(A[i], g1[i])] = e[i] - y
        for i in todo:
            x, y = look(A[i], g1[i]), look(H[i], g2[i])
            if x is not None and y is not None and abs(x + y - e[i]) < 1e-6:
                a[i], h[i] = a[i] + x, h[i] + y
                continue
            z = ss[d.run_ts_utc.values[i]]
            if A[i] in z.index and H[i] in z.index:
                prior = K * MEAN.reindex(z.columns)
                va, vh = (np.array([CHANGE[k](z.loc[t] + prior, j) for j in SPAN]) for t in (A[i], H[i]))
                hit = np.argwhere(np.abs(va[:, None] + vh[None] - d[name].values[i]) < 2e-7)
                if len(hit) == 1:
                    a[i], h[i] = va[hit[0][0]], vh[hit[0][1]]
                    continue
            left[i] += 1
        for i in np.flatnonzero(has):                              # rows logged without inputs borrow a confirmed team state
            if abs(a[i] + h[i] - d[name].values[i]) < 1e-6:
                known[(A[i], g1[i], k)], known[(H[i], g2[i], k)] = a[i], h[i]
        for i in np.flatnonzero(~has):
            a[i], h[i] = known.get((A[i], g1[i], k), a[i]), known.get((H[i], g2[i], k), h[i])
        d[f"t1_s_{k}"], d[f"t2_s_{k}"] = a, h
    return left


def solve_rosters(d, raw):
    """Returning minutes and new-coach flags.  A logged pair gives both teams' values; other opponents say which is whose."""
    lo = 1 - raw.roster_turnover_max
    raw = raw.assign(lo=lo, hi=2 * (1 - raw.roster_turnover) - lo, coaches=raw.roster_new_coach.round())
    seen = defaultdict(list)
    for r in raw.itertuples():
        seen[r.team1_away].append((r.lo, r.hi, r.team2_home, r.coaches))
        seen[r.team2_home].append((r.lo, r.hi, r.team1_away, r.coaches))
    votes = lambda t, opp, v: len({o for lo, hi, o, _ in seen[t] if o != opp and min(abs(lo - v), abs(hi - v)) < 2e-5})
    usual = {}
    for t in list(seen):
        n, v = max((votes(t, None, v), v) for lo, hi, _, _ in seen[t] for v in (lo, hi))
        if n >= 2:
            usual[t] = v
    coach = {}
    for _ in range(30):
        for t, pairs in seen.items():
            for _, _, o, c in pairs:
                if c in (0, 2):
                    coach[t] = c / 2
                elif o in coach:
                    coach.setdefault(t, 1 - coach[o])
    r1, r2 = [], []
    for r in d.itertuples():
        a, h = r.team1_away, r.team2_home
        if r.roster_turnover == r.roster_turnover:
            lo = 1 - r.roster_turnover_max
            hi = 2 * (1 - r.roster_turnover) - lo
            x, y = votes(a, h, lo) + votes(h, a, hi), votes(a, h, hi) + votes(h, a, lo)
            r1.append(lo if x > y else hi if y > x else np.nan)
            r2.append(hi if x > y else lo if y > x else np.nan)
        else:
            r1.append(usual.get(a, np.nan))
            r2.append(usual.get(h, np.nan))
    d["t1_ret_min"], d["t2_ret_min"] = r1, r2
    d["t1_new_coach"], d["t2_new_coach"] = d.team1_away.map(coach), d.team2_home.map(coach)


# ----------------------------------------------------------------------------- put together
def standardized(model, F):
    F = F[model["features"]]
    return (F - pd.Series(model["mean"])) / pd.Series(model["sd"])


def build(fwd=FWD):
    g, tempo = games(fwd), tempos(fwd)
    p, raw = logged(fwd)
    raw = raw.merge(p[["muid", "run_ts_utc", "team1_away", "team2_home"]], on=["muid", "run_ts_utc"])
    s = pd.read_csv(fwd / "spread_predictions.csv", dtype=str)
    s = s[s.kind == "prospective"].drop_duplicates(["muid", "run_ts_utc"])
    keys = ["muid", "run_ts_utc", "game_date", "team1_away", "team2_home", "ratings_snapshot"]
    d = pd.concat([p[keys], s[keys]]).drop_duplicates(["muid", "run_ts_utc"], ignore_index=True)
    d = d.merge(p[["muid", "run_ts_utc", "signal", "t1_games_in_inputs", "t2_games_in_inputs"]].rename(columns={"signal": "total_signal"}), on=["muid", "run_ts_utc"], how="left")
    d = d.merge(s[["muid", "run_ts_utc", "signal"]].rename(columns={"signal": "spread_signal"}), on=["muid", "run_ts_utc"], how="left")
    d = d.merge(raw.drop(columns=["team1_away", "team2_home"]), on=["muid", "run_ts_utc"], how="left").merge(rates(g, d), on=["muid", "run_ts_utc"], how="left")
    d["gp1"], d["gp2"] = (pd.to_numeric(d[f"t{i}_games_in_inputs"]).fillna(d[f"t{i}_s_gp"]) for i in (1, 2))
    d["unsolved"] = solve_rates(d, g)
    d["t1_s_gp"], d["t2_s_gp"] = d.gp1, d.gp2
    solve_rosters(d, raw)
    for t, col in (("t1", "team1_away"), ("t2", "team2_home")):
        d[f"{t}_tm_adjt"] = [tempo.get(x, {}).get(n, np.nan) for x, n in zip(d.ratings_snapshot, d[col])]
    # The totals model centres tempo on every Division I team on that day's schedule: the games logged that day, up to that run,
    # that day's own games already under way (they are no longer logged), and any game of a team that is rated but cannot be scored.
    slate = defaultdict(list)
    d["run_day"] = [eastern_day(r) for r in d.run_ts_utc]
    for r in p.itertuples():
        slate[(eastern_day(r.run_ts_utc), r.game_date)].append((r.run_ts_utc, r.team1_away, r.team2_home))
    extra = defaultdict(list)
    for r in g[g.team1.isin(NEW_TO_D1.values()) | g.team2.isin(NEW_TO_D1.values())].itertuples():
        if not r.team1.startswith("x") and not r.team2.startswith("x"):
            extra[str(r.date.date())] += [r.team1, r.team2]
    played = defaultdict(list)
    for r in g.itertuples():
        if not r.team1.startswith("x") and not r.team2.startswith("x"):
            played[r.date] += [r.team1, r.team2]
    lg = {}
    for key in set(zip(d.run_ts_utc, d.run_day, d.game_date, d.ratings_snapshot)):
        teams = sorted({t for x in slate[key[1:3]] if x[0] <= key[0] for t in x[1:]} | (set(played[key[1]]) - set(NEW_TO_D1.values()) - set(extra[key[2]]) if str(key[1].date()) == key[2] else set()))
        v = [tempo.get(key[3], {}).get(t) for t in teams + extra[key[2]]]
        lg[key] = np.mean(v) if v and None not in v else np.nan
    d["lg"] = [lg[k] for k in zip(d.run_ts_utc, d.run_day, d.game_date, d.ratings_snapshot)]
    out = {}
    z = standardized(S, SF.spread_features(d, S["lgm"]))
    out["spread"] = finish(d, z, S, "spread_signal", "frozen_spread_v1")
    z = standardized(T, totals_features(d))
    out["totals"] = finish(d, z, T, "total_signal", "frozen_v1")
    return out, d


def totals_features(d):
    """The frozen totals features, with the day's average tempo taken from the full slate instead of only the rows at hand."""
    x = d.assign(date=np.arange(len(d)))                            # one group per row, then replace the centring
    f = FZ.model_features(x, T["lgm"])
    a1, a2, lg = d.t1_tm_adjt, d.t2_tm_adjt, d.lg
    f["pace_sum"], f["pace_inter"] = a1 + a2 - 2 * lg, (a1 - lg) * (a2 - lg)
    f["pace_fast_slow"], f["pace_slow_side"] = np.maximum(a1, a2) - lg, np.minimum(a1, a2) - lg
    f["opp_x_pace_press"] = (a1 - lg) * (d.t2_s_d_tov - T["lgm"]["d_tov"]) + (a2 - lg) * (d.t1_s_d_tov - T["lgm"]["d_tov"])
    return f


def finish(d, z, model, signal, name):
    """Run the frozen model on the rebuilt inputs and compare with the signal logged at the time."""
    again = z.values @ np.array([model["coef"][c] for c in model["features"]])
    want = pd.to_numeric(d[signal])
    r = pd.DataFrame({"model": name, "season": 2027, "muid": d.muid, "run_ts_utc": d.run_ts_utc, "kind": "prospective", "logged_signal": want, "rebuilt_signal": np.round(again, 6)})
    r["check"] = np.where((np.abs(again - want) <= TOL) & (d.unsolved == 0), "EXACT", "NOT_VERIFIED")
    return pd.concat([r, z], axis=1)[want.notna()]


def main(fwd=FWD):
    out, _ = build(fwd)
    for k, log in (("spread", "spread_prediction_inputs.csv"), ("totals", "prediction_inputs.csv")):
        r = out[k]
        have = pd.read_csv(fwd / log, usecols=["muid", "run_ts_utc"], dtype=str) if (fwd / log).exists() else pd.DataFrame(columns=["muid", "run_ts_utc"])
        r = r[~pd.MultiIndex.from_frame(r[["muid", "run_ts_utc"]]).isin(pd.MultiIndex.from_frame(have))]
        r = r.sort_values(["run_ts_utc", "muid"])
        r[r.rebuilt_signal.notna()].to_csv(fwd / f"rebuilt_inputs_{k}.csv", index=False, float_format="%.10g")
        print(f"rebuilt {k}: {len(r)} rows had no logged inputs, {(r.check == 'EXACT').sum()} reproduce the logged signal exactly, "
              f"{r.rebuilt_signal.isna().sum()} cannot be rebuilt yet, {((r.check != 'EXACT') & r.rebuilt_signal.notna()).sum()} do not match")


if __name__ == "__main__":
    main()
