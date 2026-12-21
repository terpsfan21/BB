"""How much a half point is worth, from history: the share of games that would have won, pushed or lost had the closing
number been moved by d points for the backed side.  Built separately for favorites and underdogs (or overs and unders) and
by size of the line, because a point is not worth the same everywhere.  Used only to price a different closing number."""
import numpy as np
import pandas as pd

import historical as H
from ia_common import CACHE, PRIV

STEPS = np.arange(-10, 10.5, 0.5)
SPREAD_BINS, SPREAD_NAMES = [-0.1, 3, 6.5, 10, 15, 99], ["0-3", "3.5-6.5", "7-10", "10.5-15", "15.5+"]
TOTAL_BINS, TOTAL_NAMES = [0, 135, 145, 155, 400], ["under 135", "135-145", "145-155", "155+"]


def history(market):
    """One row per bettable side: group (favorite/underdog or over/under), size bin, points by which it beat the close."""
    if market == "spread":
        x = pd.read_parquet(CACHE / "hist_table_corrected.parquet", columns=["season", "mk", "actual", "excluded"])
        x = x[(x.excluded == "") & (x.mk * 2 % 1 == 0)]
        parts = [pd.DataFrame({"season": x.season, "kind": np.where(x.mk == 0, "favorite", np.where(np.sign(x.mk) == s, "favorite", "underdog")), "size": x.mk.abs(), "m": s * (x.actual - x.mk)}) for s in (1, -1)]
        d = pd.concat(parts)
        d["bin"] = pd.cut(d["size"], SPREAD_BINS, labels=SPREAD_NAMES).astype(str)
    else:
        g = H.games()
        x = g[g.close_total.notna() & (g.close_total * 2 % 1 == 0) & (g.season > 2015)]
        parts = [pd.DataFrame({"season": x.season, "kind": k, "size": x.close_total, "m": s * (x.total - x.close_total)}) for k, s in (("over", 1), ("under", -1))]
        d = pd.concat(parts)
        d["bin"] = pd.cut(d["size"], TOTAL_BINS, labels=TOTAL_NAMES).astype(str)
    return d


def build(d):
    """(kind, bin, half-integer or integer close matters little here) -> arrays of win and push shares per step."""
    t = {}
    for k, g in d.groupby(["kind", "bin"]):
        m = np.sort(g.m.to_numpy())
        n = len(m)
        win = 1 - np.searchsorted(m, -STEPS, side="right") / n
        push = (np.searchsorted(m, -STEPS, side="right") - np.searchsorted(m, -STEPS, side="left")) / n
        t[k] = (win, push, n)
    return t


def write_table():
    """Aggregates only: the share of past games won or pushed at each step."""
    import json
    from ia_common import ROOT
    out = {}
    for m, bins, names in (("spread", SPREAD_BINS, SPREAD_NAMES), ("total", TOTAL_BINS, TOTAL_NAMES)):
        t = build(history(m))
        out[m] = {"steps": STEPS.tolist(), "names": names, "upper": bins[1:], "rows": {f"{k}|{b}": {"win": np.round(w, 5).tolist(), "push": np.round(p, 5).tolist(), "sides": n} for (k, b), (w, p, n) in t.items()}}
    (ROOT / "src/integrity/point_value.json").write_text(json.dumps(out, separators=(",", ":")) + "\n")


def validate(market):
    """Shares learned on seasons through 2021-22, checked on 2022-23 to 2025-26."""
    d = history(market)
    a, b = build(d[d.season <= 2022]), build(d[d.season > 2022])
    rows = []
    for k in a:
        for s in (-3, -2, -1, -.5, .5, 1, 2, 3):
            i = int(np.where(STEPS == s)[0][0])
            f = lambda t: t[k][0][i] / (1 - t[k][1][i]) - t[k][0][20] / (1 - t[k][1][20])
            rows.append((k[0], k[1], s, 100 * f(a), 100 * f(b), b[k][2]))
    r = pd.DataFrame(rows, columns=["kind", "size", "points", "learned", "observed", "n"])
    r["error"] = r.learned - r.observed
    return r


def value_table(market):
    t = build(history(market))
    out = []
    for (kind, b), (w, p, n) in t.items():
        i0 = 20
        c = lambda i: 100 * w[i] / (1 - p[i])
        out.append({"kind": kind, "size": b, "games": n, "plus_half": c(i0 + 1) - c(i0), "plus_one": c(i0 + 2) - c(i0), "plus_two": c(i0 + 4) - c(i0)})
    return pd.DataFrame(out)


if __name__ == "__main__":
    write_table()
    for m in ("spread", "total"):
        v = validate(m)
        print(m, "mean abs error", v.error.abs().mean().round(2), "max", v.error.abs().max().round(2), "bias", v.error.mean().round(3)); print(value_table(m).round(2).to_string())
