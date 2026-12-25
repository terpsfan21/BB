"""The one evaluation of the 2026-27 paper-trading window. Written before the first forecast was registered.

    python -m research_v5.ops.evaluate

It refuses to read anything before 2027-04-15 05:00 UTC, and there is no option to skip that. Order of the report:
coverage and missing closes, the primary measure for each model, then the secondary measures. Returns are hypothetical
units on prices that were still shown two minutes later. Real stakes are and were zero.
"""
import csv
import datetime as dt
import json
from pathlib import Path

import numpy as np

from .engine import MODELS, POLICY
from .journal import OPS, iso, missing_anchors, now, read

DRAWS = 10_000


def released(clock=now):
    return clock() >= dt.datetime.fromisoformat(POLICY["release_utc"].replace("Z", "+00:00"))


def week(tip):
    d = (dt.datetime.fromisoformat(tip.replace("Z", "+00:00")) - dt.timedelta(hours=5)).date()
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def interval(values, weeks, draws=DRAWS, null=0.):
    """Mean with a 95% interval that resamples whole weeks, and a two-sided p-value against `null`."""
    v, w = np.asarray(values, float), np.asarray(weeks)
    if len(v) == 0:
        return dict(n=0, mean=None, low=None, high=None)
    sums = np.array([[v[w == k].sum(), (w == k).sum()] for k in sorted(set(w))])
    if len(sums) < 4:
        return dict(n=len(v), mean=float(v.mean()), low=None, high=None)
    g = np.random.default_rng(20270415)
    b = g.multinomial(len(sums), np.full(len(sums), 1 / len(sums)), size=draws) @ sums
    m = b[:, 0] / b[:, 1]
    lo, hi = np.quantile(m, [.025, .975])
    return dict(n=len(v), mean=float(v.mean()), low=float(lo), high=float(hi), p=float(min(1, 2 * min((m <= null).mean(), (m >= null).mean()) + 2 / draws)))


def payout(price):
    return price / 100 if price > 0 else 100 / -price


def in_window(tip):
    """A game without any known tip stays in the coverage table."""
    return not tip or dt.datetime.fromisoformat(tip.replace("Z", "+00:00")) < dt.datetime.fromisoformat(POLICY["window_end_utc"].replace("Z", "+00:00"))


def anchors():
    path = Path(__file__).with_name("anchors.csv")
    return [(r["stream"], r["entry"], r["sha256"]) for r in csv.DictReader(path.open())] if path.exists() else []


def evaluate(folder, finals, clock=now, published=()):
    """finals: {game_id: final total}. Every number is computed from the sealed journals."""
    if not released(clock):
        raise SystemExit(f"blinded until {POLICY['release_utc']}. Nothing was read.")
    if gone := missing_anchors(folder, list(published)):
        raise SystemExit(f"{len(gone)} published journal hashes are no longer in the journals; first {gone[0]}")
    streams = {k: read(Path(folder) / k) for k in ("opportunities", "closes", *MODELS) if (Path(folder) / k).exists()}
    book = POLICY["primary_book"]
    close = {e["body"]["game_id"]: e["body"] for e in streams["closes"] if e["body"]["book"] == book}      # the last entry counts
    first = {}
    for e in streams["opportunities"]:
        if e["kind"] == "first" and e["body"]["book"] == book:
            o = e["body"]
            tip = close.get(o["game_id"], {}).get("tip_utc") or o["tip_utc"]
            if in_window(tip):
                first[o["game_id"]] = dict(o, tip=tip or e["recorded_utc"])
    reasons = {}
    for o in first.values():
        reasons[o["reason"] or "eligible"] = reasons.get(o["reason"] or "eligible", 0) + 1
    eligible = {g for g, o in first.items() if o["eligible"]}
    out = dict(evaluated_utc=iso(now()), coverage=dict(scheduled_or_listed=len(first), outcomes=reasons, eligible=len(eligible),
                                                      eligible_but_book_absent_in_previous_poll=sum(first[g].get("book_seen_in_previous_poll") is False for g in eligible),
                                                      engine_errors=sum(e["kind"] == "engine_error" for e in streams["opportunities"]),
                                                      eligible_with_close=sum(close.get(g, {}).get("status") == "proxy" for g in eligible),
                                                      eligible_without_close=sum(close.get(g, {}).get("status") != "proxy" for g in eligible)), models={})
    table = {}
    for m in MODELS:
        entries = streams.get(m, [])
        start = next((e["body"]["activated_utc"] for e in entries if e["kind"] == "registration"), None)
        if start is None:
            continue
        checks = {e["body"]["game_id"]: e["body"]["status"] for e in entries if e["kind"] == "price_check"}
        everything = []
        for e in entries:
            f = e["body"]
            if e["kind"] != "forecast" or f["book"] != book or not f["eligible"] or f["game_id"] not in first:
                continue
            c, w = close.get(f["game_id"], {}), week(first[f["game_id"]]["tip"])
            sign = 1 if f["expected_movement"] > 0 else -1
            move = c["quote"]["point"] - f["open"] if c.get("status") == "proxy" else None
            r = dict(game=f["game_id"], week=w, move=move, pred=f["expected_movement"], signal=f["signal"], retained=checks.get(f["game_id"]) == "retained", profit=None,
                     gain=None if move is None else abs(move) - abs(move - f["expected_movement"]), clv=None if move is None else sign * move)
            if f["game_id"] in finals:
                d = sign * (finals[f["game_id"]] - f["open"])
                r["profit"] = payout(f["price_over"] if sign > 0 else f["price_under"]) if d > 0 else -1. if d < 0 else 0.
            everything.append(r)
        rows = [r for r in everything if r["move"] is not None]
        table[m] = {r["game"]: r for r in rows}
        picks = [r for r in rows if r["signal"]]
        changed = [r for r in rows if r["move"] != 0]
        signals = [r for r in everything if r["signal"]]     # a missing close does not remove a paper result
        kept = [r for r in signals if r["retained"]]
        filled = [r for r in kept if r["profit"] is not None]
        col = lambda rs, k: ([float(r[k]) for r in rs], [r["week"] for r in rs])
        out["models"][m] = dict(
            activated_utc=start, abstained=sum(e["kind"] == "abstain" and e["body"]["book"] == book for e in entries),
            primary_error_reduction_vs_unchanged=interval(*col(rows, "gain")),
            direction_right_when_line_moved=interval([float(r["clv"] > 0) for r in changed], [r["week"] for r in changed], null=.5),
            signals=len(signals), signals_without_close=len(signals) - len(picks), signals_direction_right=interval([float(r["clv"] > 0) for r in picks if r["move"]], [r["week"] for r in picks if r["move"]], null=.5),
            signals_closing_value_points=interval(*col(picks, "clv")), signals_by_price_check={s: sum(checks.get(r["game"], "none") == s for r in signals) for s in sorted({checks.get(r["game"], "none") for r in signals})},
            retained_without_final_score=len(kept) - len(filled),
            retained_paper_return_per_unit=interval(*col(filled, "profit")), retained_paper_units=float(sum(r["profit"] for r in filled)))
    if {"v3", "v4", "v5"} <= set(table):
        # Registered V5 tests: closing value of the N agreed picks minus that of the N largest forecasts of V3, and of V4.
        both = set(table["v3"]) & set(table["v4"]) & set(table["v5"])
        agreed = [r for g, r in table["v5"].items() if r["signal"] and g in both]
        tests, rest = {}, {}
        for m in ("v3", "v4"):
            order = sorted((r for g, r in table[m].items() if g in both), key=lambda r: (-abs(r["pred"]), r["game"]))
            tests[f"agreed_minus_largest_{m}"] = difference(agreed, order[:len(agreed)])
            names = {r["game"] for r in agreed}
            rest[f"agreed_minus_rest_of_{m}"] = difference(agreed, [r for r in order if r["signal"] and r["game"] not in names])
        ps = sorted((t["p"], k) for k, t in tests.items() if t["p"] is not None)
        run = 0
        for i, (p, k) in enumerate(ps):
            run = max(run, min(1, p * (len(ps) - i)))
            tests[k]["holm_p"] = run
        out["v5_agreement"] = tests
        out["v5_agreement_secondary"] = rest
    return out


def difference(a, b, draws=DRAWS):
    weeks = sorted({r["week"] for r in a + b})
    s = np.array([[sum(r["clv"] for r in a if r["week"] == w), sum(r["week"] == w for r in a), sum(r["clv"] for r in b if r["week"] == w), sum(r["week"] == w for r in b)] for w in weeks], float)
    if not a or not b or len(weeks) < 4:
        return dict(n_agreed=len(a), n_other=len(b), mean=None, low=None, high=None, p=None)
    g = np.random.default_rng(20270415)
    x = g.multinomial(len(weeks), np.full(len(weeks), 1 / len(weeks)), size=draws) @ s
    x = x[(x[:, 1] > 0) & (x[:, 3] > 0)]
    d = x[:, 0] / x[:, 1] - x[:, 2] / x[:, 3]
    lo, hi = np.quantile(d, [.025, .975])
    return dict(n_agreed=len(a), n_other=len(b), mean=float(s[:, 0].sum() / s[:, 1].sum() - s[:, 2].sum() / s[:, 3].sum()), low=float(lo), high=float(hi),
                p=float(min(1, 2 * min((d <= 0).mean(), (d >= 0).mean()) + 2 / draws)))


def main():
    if not released():
        raise SystemExit(f"blinded until {POLICY['release_utc']}. Nothing was read.")
    from .ingest import final_totals
    result = evaluate(OPS / "journal", final_totals(), published=anchors())
    path = OPS / f"evaluation/{now():%Y%m%dT%H%M%SZ}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
