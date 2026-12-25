"""Historical development figures for the private dashboard. Written apart from research_v5/study so the two can be compared.

    python -m research_v5.ops.dashboard.history <predictions.parquet> <p2_games.parquet>

Development seasons only (DraftKings, 2024 and 2026). It cannot see the live journals. Aggregates go to history.json.
"""
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
DRAWS = 4000
THRESHOLDS = [0, .5, 1, 1.5, 2, 3]
NAMES = {"V3": "V3", "V4": "V4", "V5": "V5 (V3 and V4 agree)"}


def load(predictions, games):
    d = pd.read_parquet(predictions)
    d = d[(d.book == "DraftKings") & d.season.isin([2024, 2026])].reset_index(drop=True)
    g = pd.read_parquet(games, columns=["season", "muid", "t1_conf", "t2_conf"])
    d["muid"] = d.team1 + d.team2 + d.date.dt.month.astype(str) + "-" + d.date.dt.day.astype(str)
    n = len(d)
    d = d.merge(g.drop_duplicates(["season", "muid"]), on=["season", "muid"], how="left")
    assert len(d) == n
    d["move"] = d.close_total - d.open_total
    assert np.allclose(d.move, d.move_actual)
    d["V5"] = .5 * d.V3 + .5 * d.V4
    return d


def pays(price):
    return np.where(price > 0, price / 100, 100 / np.abs(price))


def picks(d, model, t):
    """Rows the model would take at a threshold. V5 needs both models past it, on the same side."""
    if model == "V5":
        return d[(d.V3.abs() >= t) & (d.V4.abs() >= t) & (np.sign(d.V3) == np.sign(d.V4))]
    return d[d[model].abs() >= t]


def interval(values, weeks):
    ok = ~np.isnan(values)
    v, w = values[ok], np.unique(weeks[ok], return_inverse=True)[1]
    k = w.max() + 1 if len(w) else 0
    if k < 4:
        return None, None
    s = np.column_stack([np.bincount(w, v, k), np.bincount(w, minlength=k)])
    b = np.random.default_rng(7).multinomial(k, np.full(k, 1 / k), size=DRAWS) @ s
    lo, hi = np.quantile(b[:, 0] / b[:, 1], [.025, .975])
    return round(float(lo), 4), round(float(hi), 4)


def measure(d, model, ci=True):
    side, pred = np.sign(d[model].to_numpy()), d[model].to_numpy()
    move = d.move.to_numpy()
    right = np.where(move != 0, (side == np.sign(move)).astype(float), np.nan)
    clv = side * move
    result = side * (d.total.to_numpy(float) - d.open_total.to_numpy())
    price = np.where(side > 0, d.open_over, d.open_under)
    profit = np.where(result > 0, pays(price), np.where(result < 0, -1., 0.))
    profit[np.isnan(result) | np.isnan(price)] = np.nan
    out = dict(n=len(d))
    if not len(d):
        return out
    weeks = d.monday.astype(str).to_numpy()
    for k, v in dict(accuracy=right, clv=clv, roi=profit).items():
        out[k] = round(float(np.nanmean(v)), 4) if (~np.isnan(v)).any() else None
        if ci and len(d) >= 50:
            out[k + "_lo"], out[k + "_hi"] = interval(v, weeks)
    out["units"] = round(float(np.nansum(profit)), 1)
    out["close_error"] = round(float(np.abs(move - pred).mean()), 4)
    return out


def groups(d):
    a, b, same = d.V3.abs() >= 1, d.V4.abs() >= 1, np.sign(d.V3) == np.sign(d.V4)
    return [("Both at least 1 point, same side", a & b & same, "V5"), ("Both at least 2 points, same side", (d.V3.abs() >= 2) & (d.V4.abs() >= 2) & same, "V5"),
            ("Only V3 reaches 1 point", a & ~b, "V3"), ("Only V4 reaches 1 point", b & ~a, "V4"),
            ("Both reach 1 point, opposite sides (V4's side)", a & b & ~same, "V4"), ("Neither reaches 1 point (V4's side)", ~a & ~b, "V4")]


def main(predictions, games):
    d = load(predictions, games)
    seasons = {"2024": d[d.season == 2024], "2026": d[d.season == 2026], "both": d}
    out = dict(kind="historical development data", book="DraftKings", seasons={k: len(v) for k, v in seasons.items()}, names=NAMES,
               unchanged_error={k: round(float(v.move.abs().mean()), 4) for k, v in seasons.items()}, models=[], agreement=[], calibration=[], conferences=[])
    for s, x in seasons.items():
        for m in NAMES:
            for t in THRESHOLDS:
                out["models"].append(dict(season=s, model=m, threshold=t, **measure(picks(x, m, t), m)))
        for name, mask, m in groups(x):
            out["agreement"].append(dict(season=s, group=name, **measure(x[mask], m)))
        for m in NAMES:
            y = x if m != "V5" else picks(x, "V5", 0)
            for i, q in y.groupby(pd.cut(y[m], [-99, -3, -2, -1, -.5, 0, .5, 1, 2, 3, 99]), observed=True):
                if len(q) >= 20:
                    out["calibration"].append(dict(season=s, model=m, n=len(q), predicted=round(float(q[m].mean()), 3), actual=round(float(q.move.mean()), 3)))
    both = d
    for c in sorted(set(both.t1_conf.dropna()) | set(both.t2_conf.dropna())):
        x = both[(both.t1_conf == c) | (both.t2_conf == c)]
        row = dict(conference=c, games=len(x))
        for m in NAMES:
            row[m] = measure(picks(x, m, 1), m, ci=False)
            row[m]["accuracy_all"] = measure(picks(x, m, 0), m, ci=False).get("accuracy")
        out["conferences"].append(row)
    out["games_without_conference"] = int((both.t1_conf.isna() | both.t2_conf.isna()).sum())
    (HERE / "history.json").write_text(json.dumps(out, separators=(",", ":")).replace("},{", "},\n{") + "\n")
    return out


if __name__ == "__main__":
    o = main(*sys.argv[1:3])
    for r in o["models"]:
        if r["threshold"] in (0, 1):
            print(r)
    print(o["unchanged_error"], o["games_without_conference"], len(o["conferences"]))
    for r in o["agreement"]:
        print(r["season"], r["group"], {k: r.get(k) for k in ("n", "accuracy", "clv", "roi", "roi_lo", "roi_hi")})
    print([(r["conference"], r["games"], r["V3"]["n"], r["V3"].get("roi")) for r in o["conferences"]])
