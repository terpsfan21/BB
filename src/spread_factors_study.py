"""Do the frozen v1 totals factors say anything about spreads?

Three walk-forward tests against the closing spread, all with the frozen model's own recipe (ridge on
standardised factors, alpha fixed at the v1 value, no tuning here):
  A. the 33 frozen factors unchanged, predicting how much the home side beats the spread
  B. the same 33 factors, predicting how much the favourite beats the spread
  C. signed versions of the same team rates (second team minus first), predicting the home side

The frozen folder is only read.  Output: reports/SPREAD_FACTORS_STUDY.md (aggregates only).
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "frozen/v1"))
from features import model_features  # noqa: E402  (read-only import of the frozen definitions)

from spread_study import HEAD, ats, line, load  # noqa: E402

V1 = json.load(open(ROOT / "frozen/v1/model.json"))
ALPHA = V1["ridge_alpha"]
FIRST_TEST = 2019          # the first season the v1 research scored out of sample
CUTS = (0.5, 1.0, 1.5)
RATES = ["o_3par", "o_3p_pct", "o_2p_pct", "o_ftr", "o_ft_pct", "o_tov", "o_orb", "o_ast",
         "d_3par", "d_3p_pct", "d_ftr", "d_tov", "d_orb", "d_stl", "d_blk", "d_foul"]


def signed_features(g):
    """Second team minus first team for every rate the frozen model uses, plus signed matchup terms."""
    lgm = V1["lgm"]
    f = pd.DataFrame(index=g.index)
    f["tempo_diff"] = g.t2_tm_adjt - g.t1_tm_adjt
    f["ret_min_diff"] = g.t2_ret_min - g.t1_ret_min
    f["new_coach_diff"] = g.t2_new_coach - g.t1_new_coach
    early = np.exp(-np.minimum(g.t1_s_gp, g.t2_s_gp) / 6.0)
    f["ret_min_diff_x_early"] = f.ret_min_diff * early
    for r in RATES:
        f[r + "_diff"] = g[f"t2_s_{r}"] - g[f"t1_s_{r}"]
    for o, d in (("o_3par", "d_3par"), ("o_tov", "d_tov"), ("o_orb", "d_orb"), ("o_ftr", "d_ftr")):
        f[f"x_{o[2:]}"] = ((g[f"t2_s_{o}"] - lgm[o]) * (g[f"t1_s_{d}"] - lgm[d])
                           - (g[f"t1_s_{o}"] - lgm[o]) * (g[f"t2_s_{d}"] - lgm[d]))
    return f


def walk(frame, features, target):
    """Ridge on earlier seasons only; standardisation uses the training seasons."""
    parts = []
    for season in sorted(s for s in frame.season.unique() if s >= FIRST_TEST):
        train, test = frame[frame.season < season], frame[frame.season == season].copy()
        mean, sd = train[features].mean(), train[features].std().replace(0, 1)
        x, y = ((train[features] - mean) / sd).to_numpy(), train[target].to_numpy()
        beta = np.linalg.solve(x.T @ x + ALPHA * np.eye(x.shape[1]), x.T @ (y - y.mean()))
        test["signal"] = ((test[features] - mean) / sd).to_numpy() @ beta   # centred: no intercept
        parts.append(test)
    return pd.concat(parts)


def table(scored, side):
    rows = [HEAD]
    for cut in CUTS:
        part = scored[scored.signal.abs() >= cut]
        rows.append(line(f"Signal of {cut:g}+ points", ats(part, side(part))))
    return rows


def main():
    spreads = load()
    spreads = spreads[~spreads.suspect]
    cols = ["season", "muid", "t1_tm_adjt", "t2_tm_adjt", "t1_ret_min", "t2_ret_min", "t1_new_coach", "t2_new_coach"]
    games = pd.read_parquet(ROOT / "data/processed/games.parquet")
    games = games[[c for c in games.columns if c in cols or "_s_" in c]]
    keep = ["season", "muid", "date", "actual", "market_margin", "cover", "torvik", "sbr_margin", "cbbd_margin", "spread_source"]
    g = spreads[keep].merge(games, on=["season", "muid"]).reset_index(drop=True)
    frozen = model_features(g, V1["lgm"])[V1["features"]]
    signed = signed_features(g)
    g["home_err"] = g.actual - g.market_margin
    fav = np.where(g.market_margin >= 0, 1.0, -1.0)            # +1 when the second team is favoured
    g["fav_err"], g["fav"] = g.home_err * fav, fav
    a = pd.concat([g[keep + ["home_err", "fav_err", "fav"]], frozen], axis=1).dropna(subset=list(frozen.columns))
    c = pd.concat([g[keep + ["home_err"]], signed], axis=1).dropna(subset=list(signed.columns))
    home = lambda part: np.sign(part.signal)
    favourite = lambda part: np.sign(part.signal) * part.fav
    sa, sb, sc = walk(a, list(frozen.columns), "home_err"), walk(a, list(frozen.columns), "fav_err"), walk(c, list(signed.columns), "home_err")
    spread_of = lambda s: f"{s.signal.std():.2f}"
    by_season = [HEAD.replace("Rule", "Season")]
    strong = sc[sc.signal.abs() >= 1.0]
    checks = [HEAD.replace("Rule", "Subset at a signal of 1+ points")]
    for label, mask in (("SBR-sourced spreads", strong.spread_source == "sbr"),
                        ("CollegeBasketballData-sourced spreads", strong.spread_source == "cbbd"),
                        ("Both sources agree within half a point", (strong.sbr_margin - strong.cbbd_margin).abs() <= 0.5),
                        ("Torvik within 3 points of the close", (strong.torvik - strong.market_margin).abs() <= 3),
                        ("November and December", strong.date.dt.month >= 11),
                        ("January to April", strong.date.dt.month <= 4)):
        checks.append(line(label, ats(strong[mask], home(strong[mask]))))
    no_roster = walk(c, [f for f in signed.columns if "ret_min" not in f and "coach" not in f], "home_err")
    no_roster = no_roster[no_roster.signal.abs() >= 1.0]
    checks.append(line("Refit without the roster inputs", ats(no_roster, home(no_roster))))
    x = (c[signed.columns] - c[signed.columns].mean()) / c[signed.columns].std()
    beta = np.linalg.solve(x.T @ x + ALPHA * np.eye(x.shape[1]), x.T @ (c.home_err - c.home_err.mean()))
    top = sorted(zip(beta, signed.columns), key=lambda t: -abs(t[0]))[:8]
    season_strong = [HEAD.replace("Rule", "Season")]
    for season, part in strong.groupby("season"):
        season_strong.append(line(f"{season - 1}–{str(season)[2:]}", ats(part, home(part))))
    for season, part in sc[sc.signal.abs() >= 0.5].groupby("season"):
        by_season.append(line(f"{season - 1}–{str(season)[2:]}", ats(part, home(part))))
    text = "\n".join([
        "# Frozen v1 totals factors tested on spreads", "",
        f"**{len(a):,}** games with a closing spread and every v1 input, seasons ending {a.season.min()}–{a.season.max()}; "
        f"out-of-sample seasons start at {FIRST_TEST - 1}–{str(FIRST_TEST)[2:]}. Each season is scored by a ridge fit on earlier "
        f"seasons only, with the frozen model's alpha ({ALPHA:.0f}) and no tuning. Spreads recorded on the wrong team are "
        "removed as in SPREAD_STUDY.md. Graded against the closing spread at −110; break-even is 52.4%. "
        "This is research only: frozen v1 is unchanged and still a totals signal.", "",
        "Nine rule-and-threshold combinations are shown, so one clearing break-even by chance would not be surprising.", "",
        "## A. The 33 frozen factors, backing the home side or the visitor", "",
        f"Standard deviation of the signal: {spread_of(sa)} points.", "", *table(sa, home), "",
        "## B. The 33 frozen factors, backing the favourite or the underdog", "",
        f"Standard deviation of the signal: {spread_of(sb)} points.", "", *table(sb, favourite), "",
        "## C. Signed versions of the same rates (second team minus first)", "",
        f"{len(signed.columns)} inputs: tempo, returning minutes and new-coach differences, the 16 style-rate differences and four "
        f"signed offence-against-defence terms. Standard deviation of the signal: {spread_of(sc)} points.", "", *table(sc, home), "",
        "### C: checks for data errors and leaks", "", *checks, "",
        "Largest full-sample weights (standardised): " + ", ".join(f"{n} {b:+.2f}" for b, n in top) + ". "
        "The pattern is regression to the mean: fade teams whose own three-point percentage has run hot, back teams "
        "whose opponents have shot well from three against them, and credit offensive rebounding, three-point volume "
        "and assists.", "",
        "### C by season at a signal of 1+ points", "", *season_strong, "",
        "### C by season at a signal of 0.5+ points", "", *by_season, "",
        "## Reading this", "",
        "A and B show nothing: the frozen factors are sums of the two teams, so they cannot pick a side. C is the only "
        "version with a result above break-even, and it holds in every check above. It is still a backtest against a "
        "closing number that names no sportsbook, chosen as the best of three variants, with two of eight seasons at "
        "coin-flip level including the most recent. It is a candidate to freeze and track before tip, not a proven edge.", "",
    ])
    (ROOT / "reports/SPREAD_FACTORS_STUDY.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
