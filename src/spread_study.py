"""First look at spreads: do Torvik's pregame margin or the independent ratings beat the closing spread?

Reads the private closing-spread table (src/build_spreads.py) and writes reports/SPREAD_STUDY.md with
aggregate results only.  Every forecast is walk-forward; rules and thresholds are fixed in this file.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from team_ratings import GAME_COLUMNS, HISTORY, completed, walk_forward

ROOT = Path(__file__).resolve().parents[1]
SPREADS = ROOT / "data/raw/spreads/closing_spreads.parquet"
BREAK_EVEN = 110 / 210
GAPS = (2.0, 3.0, 4.0)
MODEL_CUTS = (0.5, 1.0, 1.5)


def load():
    cols = GAME_COLUMNS + ["pre_t1_pts", "pre_t2_pts"]
    games = completed(pd.read_parquet(HISTORY, columns=cols))
    mine = walk_forward(games)
    mine["mine"] = mine.model_home - mine.model_away
    g = mine.merge(pd.read_parquet(SPREADS), on=["season", "muid"], how="left")
    g["torvik"] = g.pre_t2_pts - g.pre_t1_pts
    g["actual"] = g.t2_pts - g.t1_pts
    # Where both sources exist they must agree within 3 points; otherwise the game is dropped.
    clash = g.sbr_margin.notna() & g.cbbd_margin.notna() & ((g.sbr_margin - g.cbbd_margin).abs() > 3)
    g = g[g.market_margin.notna() & ~clash & (g.season > g.season.min())].copy()
    g["cover"] = np.sign(g.actual - g.market_margin)      # +1 team2 covers, -1 team1 covers, 0 push
    # A spread recorded on the wrong team looks like a huge model edge and "wins" about 90% of the time.
    # Flag games where Torvik and the recorded spread favour opposite teams by 4+ points each; the flag
    # uses pregame numbers only.  Results are reported with these games removed.
    g["suspect"] = (np.sign(g.torvik) != np.sign(g.market_margin)) & (g.torvik.abs() >= 4) & (g.market_margin.abs() >= 4)
    return g


def ats(rows, side):
    """side: +1 backs team2, -1 backs team1.  Returns record and return at -110."""
    result = rows.cover * side
    wins, losses, pushes = int((result > 0).sum()), int((result < 0).sum()), int((result == 0).sum())
    n = wins + losses
    if n == 0:
        return dict(bets=0)
    units = wins * (100 / 110) - losses
    days = pd.DataFrame({"w": result > 0, "n": result != 0}).groupby(rows.date.values).sum()
    rng = np.random.default_rng(7)
    idx = rng.integers(0, len(days), (2000, len(days)))
    boot = days.w.values[idx].sum(1) / np.maximum(days.n.values[idx].sum(1), 1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return dict(bets=n, wins=wins, losses=losses, pushes=pushes, pct=100 * wins / n, lo=100 * lo, hi=100 * hi,
                roi=100 * units / (n + pushes))


def line(label, r):
    if not r.get("bets"):
        return f"| {label} | 0 | | | | |"
    return (f"| {label} | {r['bets']:,} | {r['wins']:,}–{r['losses']:,} | {r['pct']:.1f}% | "
            f"{r['lo']:.1f}% to {r['hi']:.1f}% | {r['roi']:+.1f}% |")


HEAD = "| Rule | Bets | Record | Win rate | 95% interval | Return at −110 |\n|:--|--:|:--|--:|:--|--:|"


def gap_rules(g):
    out = [HEAD]
    for name in ("torvik", "mine"):
        for cut in GAPS:
            diff = g[name] - g.market_margin
            rows = g[diff.abs() >= cut]
            out.append(line(f"{'Torvik' if name == 'torvik' else 'My ratings'} differs from the close by {cut:g}+", ats(rows, np.sign(diff[rows.index]))))
    for cut in GAPS:
        dt, dm = g.torvik - g.market_margin, g.mine - g.market_margin
        rows = g[(dt.abs() >= cut) & (dm.abs() >= cut) & (np.sign(dt) == np.sign(dm))]
        out.append(line(f"Both differ by {cut:g}+ on the same side", ats(rows, np.sign(dt[rows.index]))))
    return "\n".join(out)


def market_error_model(g):
    """Each season is predicted by a least-squares fit on all earlier seasons only."""
    parts = []
    g = g.dropna(subset=["torvik", "mine"]).copy()
    g["x1"], g["x2"], g["err"] = g.torvik - g.market_margin, g.mine - g.market_margin, g.actual - g.market_margin
    coefs = []
    for season in sorted(g.season.unique())[2:]:
        train, test = g[g.season < season], g[g.season == season].copy()
        x = np.column_stack([np.ones(len(train)), train.x1, train.x2])
        beta = np.linalg.lstsq(x, train.err, rcond=None)[0]
        test["signal"] = beta[0] + beta[1] * test.x1 + beta[2] * test.x2
        coefs.append((season, *beta))
        parts.append(test)
    return pd.concat(parts), coefs


def main():
    raw = load()
    raw_signals, _ = market_error_model(raw)
    bad = raw_signals[raw_signals.suspect & (raw_signals.signal.abs() >= 1.0)]
    bad_record = ats(bad, np.sign(bad.signal))
    raw_rows = raw_signals[raw_signals.signal.abs() >= 1.0]
    raw_record = ats(raw_rows, np.sign(raw_rows.signal))
    g = raw[~raw.suspect].copy()
    both = g.dropna(subset=["torvik", "mine"])
    mae = lambda col, rows=both: (rows[col] - rows.actual).abs().mean()
    acc = ["| Forecast | Games | Margin MAE | Bias |", "|:--|--:|--:|--:|"]
    for label, col in (("Closing spread", "market_margin"), ("Torvik pregame", "torvik"), ("My ratings v2", "mine")):
        acc.append(f"| {label} | {len(both):,} | {mae(col):.2f} | {(both[col] - both.actual).mean():+.2f} |")
    signals, coefs = market_error_model(g)
    model = [HEAD]
    for cut in MODEL_CUTS:
        rows = signals[signals.signal.abs() >= cut]
        model.append(line(f"Signal of {cut:g}+ points", ats(rows, np.sign(rows.signal))))
    seasons = [HEAD.replace("Rule", "Season")]
    rows = signals[signals.signal.abs() >= 1.0]
    for season, part in rows.groupby("season"):
        seasons.append(line(f"{season - 1}–{str(season)[2:]}", ats(part, np.sign(part.signal))))
    by_source = g.groupby("spread_source").size().to_dict()
    text = "\n".join([
        "# Spread study: first look", "",
        f"**{len(g):,}** Division I games from seasons ending {g.season.min()}–{g.season.max()} with a closing spread "
        f"({by_source.get('sbr', 0):,} from the SBR season files, {by_source.get('cbbd', 0):,} from CollegeBasketballData). "
        "Where both sources list a game they must agree within 3 points or the game is dropped. Bets are graded against "
        f"the closing spread at −110, where break-even is {100 * BREAK_EVEN:.1f}%. Intervals resample whole dates.", "",
        "Limits: the close is a benchmark, not a price anyone was guaranteed; the sources do not name one sportsbook; "
        "Torvik is the archived pregame projection. Nothing here is applied to the hub or to frozen v1.", "",
        "## Data check: spreads recorded on the wrong team", "",
        f"{int(raw.suspect.sum()):,} games ({100 * raw.suspect.mean():.2f}%) have Torvik and the recorded spread favouring opposite "
        "teams by 4 or more points each. Those are almost certainly spreads attached to the wrong side, and they are removed "
        f"from everything below. Left in, the market-error model at a 1+ point signal shows {raw_record['wins']:,}–{raw_record['losses']:,} "
        f"({raw_record['pct']:.1f}%), but the suspect games alone go {bad_record['wins']}–{bad_record['losses']} "
        f"({bad_record['pct']:.0f}%), which no real edge produces. The apparent profit was this artifact.", "",
        "## Accuracy on the same games", "", *acc, "",
        "## Siding with a model when it disagrees with the close", "", gap_rules(g), "",
        "## Market-error model (walk-forward)", "",
        "Target: final margin minus closing spread. Inputs: Torvik minus close and my ratings minus close. "
        "Each season is predicted from earlier seasons only; the first two seasons train only.", "", *model, "",
        "### By season at a signal of 1+ points", "", *seasons, "",
        "Fitted weights by test season (intercept, Torvik gap, my-ratings gap): "
        + "; ".join(f"{s}: {a:+.2f}, {b:+.3f}, {c:+.3f}" for s, a, b, c in coefs) + ".", "",
    ])
    (ROOT / "reports/SPREAD_STUDY.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
