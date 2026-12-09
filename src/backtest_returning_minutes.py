"""Compare fixed preseason carryover and returning-minutes carryover with the existing baseline."""
import pandas as pd

from backtest_team_ratings import paired_interval, scores, seasons, table
from team_ratings import BENCHMARK_COLUMNS, GAME_COLUMNS, HISTORY, RETURNING_COLUMNS, ROOT, completed, walk_forward

BASELINE = "Baseline"
FIXED = "Flat 50% prior"
RETURNING = "Returning-minutes prior"
MODELS = [BASELINE, FIXED, RETURNING]
BENCHMARKS = [*MODELS, "Torvik", "Close"]


def main():
    data = pd.read_parquet(HISTORY, columns=GAME_COLUMNS + BENCHMARK_COLUMNS + RETURNING_COLUMNS)
    replay = walk_forward(completed(data), compare_priors=True)
    games = replay[replay.season > replay.season.min()].copy()
    games["actual_total"] = games.t1_pts + games.t2_pts
    games["actual_margin"] = games.t2_pts - games.t1_pts
    games["Torvik"] = games.pre_total
    games["Close"] = games.close_total
    for name, tag in zip(MODELS, ("model", "fixed", "returning")):
        games[name] = games[f"{tag}_away"] + games[f"{tag}_home"]

    joint = games.dropna(subset=BENCHMARKS)
    november = joint[joint.date.dt.month.eq(11)]
    recent = joint[joint.season.ge(2023)]
    segments = [("Full season", joint), ("November", november),
                ("2022–23 onward", recent), ("Recent November", recent[recent.date.dt.month.eq(11)])]
    totals = scores(joint, "actual_total", BENCHMARKS, lambda _: segments)
    changes = []
    for label, sample in segments[:2]:
        for benchmark in [BASELINE, FIXED, "Torvik", "Close"]:
            changes.append(f"- {label} vs. {benchmark}: "
                           + paired_interval(sample, "actual_total", RETURNING, benchmark) + ".")

    margins = games.assign(Torvik=games.pre_t2_pts - games.pre_t1_pts)
    for name, tag in zip(MODELS, ("model", "fixed", "returning")):
        margins[name] = margins[f"{tag}_home"] - margins[f"{tag}_away"]

    report = [
        "# Returning-minutes preseason prior", "",
        "Same scoring model, game-day cutoffs and fixed ridge penalties as the independent baseline. "
        "The preseason prior centers each team's offensive and defensive effect on its previous season-end effect "
        "multiplied by its returning share of last season's minutes. Pace, national intercepts and home-court treatment "
        "are unchanged. The flat 50% control carries forward the same team effects without using the size of each team's "
        "returning share. A missing returning share or missing past team effect gives zero carryover in the affected model. "
        "The first archived season trains prior effects only. As current-season games accumulate, they outweigh the prior.", "",
        "Historical roster membership was reconstructed from season player files. The minutes in the numerator come "
        "from the previous season, but the current-season player list is not a verified opening-night roster snapshot. "
        "This is a retrospective sensitivity test and needs forward replication with dated preseason rosters.", "",
        "Totals are compared on identical games with all benchmarks present, across 2015–16 through 2025–26. "
        "Close is SBR or the archive's ESPN multi-book closing proxy. Torvik is the frozen pregame forecast. "
        "Margins are against Torvik because the archive lacks signed closing spreads. Positive bias means the forecast is high.", "",
        "## Totals on matched games", "", table(totals), "",
        "Changes below are MAE with the returning-minutes prior minus benchmark MAE. Negative means improvement. "
        "Intervals resample game dates within each season and are descriptive.", "", *changes, "",
        "## Matched totals by season", "", table(scores(joint, "actual_total", BENCHMARKS, seasons)), "",
        "## Scoring margins on matched games", "",
        table(scores(margins, "actual_margin", [*MODELS, "Torvik"],
                     lambda d: [("Full season", d), ("November", d[d.date.dt.month.eq(11)])])), "",
    ]
    out = ROOT / "reports/RETURNING_MINUTES_BACKTEST.md"
    out.write_text("\n".join(report), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
