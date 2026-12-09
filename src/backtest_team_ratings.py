"""Walk-forward evaluation of the independent team-ratings baseline."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from team_ratings import BENCHMARK_COLUMNS, GAME_COLUMNS, HISTORY, ROOT, completed, walk_forward

GAP = 1.5


def scores(games, actual, predictors, group):
    shared = games.dropna(subset=[actual, *predictors])
    rows = []
    for name, sample in group(shared):
        for predictor in predictors:
            error = sample[predictor] - sample[actual]
            rows.append({"Sample": name, "Forecast": predictor, "Games": len(sample),
                         "MAE": error.abs().mean(), "RMSE": np.sqrt((error ** 2).mean()),
                         "Bias": error.mean()})
    return pd.DataFrame(rows)


def seasons(games):
    return [(str(y), rows) for y, rows in games.groupby("season")]


def paired_interval(games, actual, left, right):
    """Percentile bootstrap of the difference in MAE, resampling dates within seasons."""
    sample = games.dropna(subset=[actual, left, right])
    differences = (sample[left] - sample[actual]).abs() - (sample[right] - sample[actual]).abs()
    block = sample.assign(diff=differences).groupby(["season", "date"])["diff"].agg(["sum", "count"])
    rng = np.random.default_rng(20261209)
    totals, counts = np.zeros(2000), np.zeros(2000)
    for _, season in block.groupby(level=0):
        i = rng.integers(len(season), size=(len(totals), len(season)))
        totals += season["sum"].to_numpy()[i].sum(axis=1)
        counts += season["count"].to_numpy()[i].sum(axis=1)
    lo, hi = np.quantile(totals / counts, [0.025, 0.975])
    return f"{len(sample):,} games, {differences.mean():+.2f} points (95% date-block interval {lo:+.2f} to {hi:+.2f})"


def directions(games):
    sample = games.dropna(subset=["Close", "Torvik", "Our ratings"]).copy()
    rows = []
    for source, segment in [("All", sample), *list(sample.groupby("close_source"))]:
        for predictor in ["Our ratings", "Torvik"]:
            gap = segment[predictor] - segment.Close
            result = ((segment.actual_total - segment.Close) * np.sign(gap)).loc[gap.abs().ge(GAP)]
            wins, losses, pushes = int(result.gt(0).sum()), int(result.lt(0).sum()), int(result.eq(0).sum())
            rows.append({"Source": source, "Forecast": predictor, "Signals": len(result),
                         "Wins": wins, "Losses": losses, "Pushes": pushes,
                         "Win % ex. pushes": 100 * wins / (wins + losses) if wins + losses else np.nan})
    return pd.DataFrame(rows)


def table(frame):
    return frame.to_markdown(index=False, floatfmt=".2f", disable_numparse=[0, 1])


def run(history):
    games = walk_forward(history)
    games["actual_total"] = games.t1_pts + games.t2_pts
    games["actual_margin"] = games.t2_pts - games.t1_pts
    games["Our ratings"] = games.model_away + games.model_home
    games["Torvik"] = games.pre_total
    games["Close"] = games.close_total
    totals = ["Our ratings", "Torvik", "Close"]
    joint = games.dropna(subset=totals)
    by_segment = lambda rows: [("All", rows), ("November", rows[rows.date.dt.month.eq(11)]),
                               ("Neutral", rows[rows.neutral.eq(1)]), *list(rows.groupby("close_source"))]
    total_scores = scores(joint, "actual_total", totals, by_segment)
    season_scores = scores(joint, "actual_total", totals, seasons)
    totals_torvik = scores(games, "actual_total", totals[:2], lambda rows: [("All", rows)])
    margins = games.assign(**{"Our ratings": games.model_home - games.model_away,
                              "Torvik": games.pre_t2_pts - games.pre_t1_pts})
    margin_scores = scores(margins, "actual_margin", totals[:2],
                           lambda rows: [("All", rows), *seasons(rows)])
    return "\n".join([
        "# Independent team ratings v2 walk-forward backtest", "",
        f"**{len(games):,}** Division I games from season ending years {games.season.min()}–{games.season.max()}. "
        "A game's forecast uses only earlier dates in its season. The national scoring and pace intercept priors use "
        "the previous season's results, with fixed defaults for the first season. From the second season on, each team starts at half of its "
        "previous season-end offensive and defensive effects, and the home edge is anchored to the previous season's "
        "settled value (v2; v1 started every team at zero and left the home edge free, which doubled it in November). "
        "The baseline uses equal game weights, fixed ridge penalties and no sportsbook or Torvik inputs.", "",
        "Total and margin errors use final scores including overtime. Projected points use regulation-length pace. "
        "Positive bias means the forecast is high. For margins, positive means the second-listed team outscores the first.", "",
        "Torvik is the archived pregame projection, never the later recomputed projection. The closing-total benchmark "
        "is the repository's SBR close or ESPN multi-book closing proxy. The archive has no reliable signed closing spread, "
        "so the margin comparison is against Torvik only.", "",
        "## Totals on the common model, Torvik and close sample", "", table(total_scores), "",
        "Paired MAE difference, our ratings minus Torvik: " + paired_interval(joint, "actual_total", "Our ratings", "Torvik") + ".", "",
        "Paired MAE difference, our ratings minus close: " + paired_interval(joint, "actual_total", "Our ratings", "Close") + ".", "",
        "### Totals by season on the common sample", "", table(season_scores), "",
        "### Totals on all games with archived Torvik totals", "", table(totals_torvik), "",
        "## Scoring margin vs. Torvik", "", table(margin_scores), "",
        "Paired MAE difference, our ratings minus Torvik: " + paired_interval(margins, "actual_margin", "Our ratings", "Torvik") + ".", "",
        "## Direction against the closing total", "",
        "Exploratory check at a fixed 1.5-point difference from the recorded close. Both models start from the same "
        "eligible games, then flag their own subsets. These counts do not establish that the benchmark quote was available "
        "to bet, and the table makes no claims about return after prices or execution.", "", table(directions(joint)), "",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "reports/TEAM_RATINGS_BACKTEST.md")
    args = parser.parse_args()
    history = completed(pd.read_parquet(HISTORY, columns=GAME_COLUMNS + BENCHMARK_COLUMNS))
    args.output.write_text(run(history), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
