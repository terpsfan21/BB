"""Sections 10, 11 and 12 on the live record: execution timing, closing-line value and matched controls.

Control design, fixed before any control result was looked at:
  spread  one non-selected side per bet, drawn with replacement from sides of games V1 scored but did not flag, same
          FanDuel entry rule, matched on favorite/underdog, home/road/neutral, spread size (0-6.5, 7-12, 12.5+) and hours before
          tip at entry (under 12, 12-36, 36+).  If a cell is empty: drop hours, then site.
  totals  same, DraftKings log, matched on over/under, total size (four bins), hours before tip and calendar half (Nov, Dec)
  10,000 draws, seed 20261221.  Outcomes: return at entry, points gained by the close, price-adjusted value against the close.
Benchmark: six hours before tip, back the side the same book's line has moved toward by a point or more since it was first seen."""
import numpy as np
import pandas as pd
from scipy import stats

import altline as A
from ia_common import CACHE, CLV, FWD, PRIV, SEED, G, IQ, R, by_game, date_boot, espn_totals, finals, save, validated

v, fin = validated(), finals()
logs = {m: pd.read_csv(FWD / c["log"], dtype=str) for m, c in R.MODELS.items()}
SQ, TQ = by_game(v, "spread"), by_game(v, "total")
EQ, _ = espn_totals(logs["totals_v1"], v)
bets = {k: pd.read_csv(PRIV / f"bets_{k}.csv") for k in ("spread_v1", "totals_v1", "totals_v1_fanduel")}
rng = np.random.default_rng(SEED)
MKT = {"spread_v1": "spread", "totals_v1": "total", "totals_v1_fanduel": "total"}


def kind_of(market, side, own_line):
    return side if market == "total" else ("favorite" if own_line <= 0 else "underdog")


def closing(market, gid, side, tip):
    """Last verified pre-tip number at each book, for the backed side.  Consensus = median line of the books that have a
    verified quote in the final 60 minutes, with the median of their no-vig chances."""
    Q = SQ if market == "spread" else TQ
    out = {}
    for b in ("FanDuel", "DraftKings", "Pinnacle", "BetMGM"):
        q = Q.get((gid, b))
        if q is None:
            continue
        w = q[(q.ts < tip) & (q.status == IQ.VALID)]
        if len(w):
            r = w.iloc[-1]
            out[b] = {"line": R.own_line(market, side, r.point), "price": R.own_price(market, side, r), "other": float(r.price2 if side in ("home", "over") else r.price1),
                      "minutes_before_tip": (tip - r.ts).total_seconds() / 60, "seen_utc": r.obs_ts_utc}
    near = [c for c in out.values() if c["minutes_before_tip"] <= 60]
    if len(near) >= 2:
        out["Consensus"] = {"line": float(np.median([c["line"] for c in near])), "fair": float(np.median([CLV.fair(c["price"], c["other"]) for c in near])),
                            "minutes_before_tip": max(c["minutes_before_tip"] for c in near), "books": len(near)}
    return out


def value(market, side, line, price, close):
    if close is None or not np.isfinite(line) or not np.isfinite(price):
        return None
    k = kind_of(market, side, line)
    if "fair" in close:                                            # consensus: a synthetic two-way price at its no-vig chance
        p = close["fair"]
        return CLV.value(market, k, line, price, close["line"], CLV.american(p), CLV.american(1 - p))
    return CLV.value(market, k, line, price, close["line"], close["price"], close["other"])


# ------------------------------------------------------------------ closing-line value
clv, rows = {}, []
for name, d in bets.items():
    market = MKT[name]
    for r in d[d.record.isin(["original", "gameday"]) & d.home_pts.notna() & d.entry_line.notna()].itertuples():
        tip = pd.Timestamp(r.tip_utc)
        c = closing(market, r.gid, r.side, tip)
        if name == "totals_v1" and np.isfinite(r.dk_close_line):
            c["DraftKings close (ESPN record)"] = {"line": r.dk_close_line, "price": r.dk_close_price, "other": r.dk_close_other_price, "minutes_before_tip": np.nan, "seen_utc": None}
        for src, q in c.items():
            e = value(market, r.side, r.entry_line, r.entry_price, q)
            if e is None:
                continue
            rows.append({"model": name, "record": r.record, "gid": r.gid, "event_id": r.event_id, "game_date": r.game_date, "pick": r.pick, "side": r.side, "entry_line": r.entry_line, "entry_price": r.entry_price,
                         "entry_seen_utc": r.entry_seen_utc, "entry_status": r.entry_status, "closing_source": src, "closing_line": q["line"], "closing_price": q.get("price"), "closing_other_price": q.get("other"),
                         "closing_seen_utc": q.get("seen_utc"), "minutes_before_tip": q["minutes_before_tip"], "point_clv": e["points"], "close_no_vig_pct": 100 * e["close_fair"], "entry_fair_pct": 100 * e["entry_fair"],
                         "break_even_pct": 100 * e["break_even"], "price_adjusted_clv_pct": 100 * (e["entry_fair"] - e["break_even"]), "ev_vs_close_pct": 100 * e["ev"], "profit": r.entry_profit})
C = pd.DataFrame(rows)
C.to_csv(PRIV / "clv_bets.csv", index=False)
for (m, rec, src), x in C.groupby(["model", "record", "closing_source"]):
    ci, _ = date_boot(x.ev_vs_close_pct / 100, x.game_date)
    cp, _ = date_boot(x.point_clv / 100, x.game_date)
    n = int(((bets[m].record == rec) & bets[m].home_pts.notna()).sum())
    clv.setdefault(m, {}).setdefault(rec, {})[src] = {
        "bets": len(x), "coverage_pct": 100 * len(x) / n, "point_clv": x.point_clv.mean(), "point_clv_lo": cp[0], "point_clv_hi": cp[1], "better_pct": 100 * (x.point_clv > 0).mean(), "worse_pct": 100 * (x.point_clv < 0).mean(),
        "median_point_clv": x.point_clv.median(), "close_no_vig_pct": x.close_no_vig_pct.mean(), "ev_vs_close_pct": x.ev_vs_close_pct.mean(), "ev_lo": ci[0], "ev_hi": ci[1], "positive_ev_pct": 100 * (x.ev_vs_close_pct > 0).mean(),
        "actual_roi_pct": 100 * x.profit.mean(), "median_minutes_before_tip": x.minutes_before_tip.median(), "stale_close_30min_pct": 100 * (x.minutes_before_tip >= 30).mean()}
vt = {m: {"mean_abs_error_pct_points": A.validate(m).error.abs().mean(), "max_abs_error": A.validate(m).error.abs().max(), "table": A.value_table(m).to_dict("records")} for m in ("spread", "total")}
save("clv", {"live": clv, "point_value": vt})

# ------------------------------------------------------------------ execution timing
timing = {}
HORIZONS = (72, 48, 24, "game-day 11:00 ET", 6, 1)
for model, Q, book in (("spread_v1", SQ, "FanDuel"), ("totals_v1", TQ, "DraftKings")):
    market = R.MODELS[model]["market"]
    p = R.eligible(model, logs[model])
    p = p[p.muid.isin(fin) & (p.tip >= pd.Timestamp("2026-12-09T22:00Z"))]         # the quote archive starts December 9
    timing[model] = {}
    for h in HORIZONS:
        n = {"games": 0, "with_prediction": 0, "qualifying": 0, "with_quote_in_30_min": 0}
        got = []
        for gid, g in p.groupby("muid"):
            tip = g.tip.iloc[0]
            t = tip - pd.Timedelta(hours=h) if not isinstance(h, str) else pd.Timestamp(f"{g.game_day.iloc[0]} 11:00", tz="America/New_York").tz_convert("UTC")
            if t >= tip:
                continue
            n["games"] += 1
            k = g[g.run <= t]
            if k.empty:
                continue
            n["with_prediction"] += 1
            r = k.iloc[-1]
            if not r.qualifies:
                continue
            n["qualifying"] += 1
            q = Q.get((gid, book))
            one = IQ.quote_at(q, t, tip) if q is not None else None
            if one is None:
                continue
            n["with_quote_in_30_min"] += 1
            ln, pr = R.own_line(market, r.side, one.point), R.own_price(market, r.side, one)
            o, pf = G.grade(market, r.side, ln, pr, *fin[gid])
            cl = closing(market, gid, r.side, tip).get(book)
            e = value(market, r.side, ln, pr, cl)
            got.append((g.game_day.iloc[0], o, pf, e["points"] if e else np.nan, 100 * e["ev"] if e else np.nan))
        z = pd.DataFrame(got, columns=["d", "o", "p", "clv", "ev"])
        if len(z):
            ci, _ = date_boot(z.p, z.d)
            n.update(wins=int((z.o == "W").sum()), losses=int((z.o == "L").sum()), units=z.p.sum(), roi_pct=100 * z.p.mean(), roi_lo=ci[0], roi_hi=ci[1], point_clv=z.clv.mean(), ev_vs_close_pct=z.ev.mean())
        timing[model][str(h) + (" h" if not isinstance(h, str) else "")] = n
    # quote survival after the verified entry
    d = bets["spread_v1" if model == "spread_v1" else "totals_v1_fanduel"]
    d = d[(d.record == "original") & d.entry_line.notna()]
    sv = {}
    for k in R.DELAYS_MIN:
        w = d[d[f"delay{k}_line"].notna()]
        gain = (w.entry_line - w[f"delay{k}_line"]) if market == "spread" else np.where(w.side == "over", w[f"delay{k}_line"] - w.entry_line, w.entry_line - w[f"delay{k}_line"])
        sv[f"{k} min"] = {"entries": len(d), "observed": len(w), "same_line_and_price_pct": 100 * float(((gain == 0) & (w.entry_price == w[f"delay{k}_price"])).mean()), "same_line_pct": 100 * float((gain == 0).mean()),
                          "line_got_worse_pct": 100 * float((gain > 0).mean()), "line_got_better_pct": 100 * float((gain < 0).mean()), "mean_points_lost": float(np.mean(gain))}
    timing[model]["quote_survival" + ("" if model == "spread_v1" else " (FanDuel totals)")] = sv
o = bets["spread_v1"][(bets["spread_v1"].record == "original") & bets["spread_v1"].home_pts.notna()].copy()
o["lead"] = (pd.to_datetime(o.tip_utc) - pd.to_datetime(o.logged_utc)).dt.total_seconds() / 3600
o["seen_lead"] = (pd.to_datetime(o.tip_utc) - pd.to_datetime(o.entry_seen_utc)).dt.total_seconds() / 3600
timing["spread_v1"]["prediction_lead_hours"] = {"median": o.lead.median(), "share_72h_plus_pct": 100 * (o.lead >= 72).mean()}
timing["spread_v1"]["entry_lead_hours"] = {"median": o.seen_lead.median(), "q10": o.seen_lead.quantile(.1), "q90": o.seen_lead.quantile(.9)}
save("timing", timing)


# ------------------------------------------------------------------ matched controls
def universe(model, Q, book):
    """Both sides of every scored game at the same entry rule, with the model's own selection marked."""
    market = R.MODELS[model]["market"]
    s = R.select(model, logs[model])
    s = s[(s.record == "original") & s.muid.isin(fin)]
    out = []
    for r in s.itertuples():
        q = Q.get((r.muid, book))
        if q is None:
            continue
        e = IQ.select_entry(q, r.run, r.tip)["verified"]
        if e is None:
            continue
        cl = IQ.select_close(q, r.run, r.tip)
        for side in (("home", "away") if market == "spread" else ("over", "under")):
            ln, pr = R.own_line(market, side, e.point), R.own_price(market, side, e)
            oc, pf = G.grade(market, side, ln, pr, *fin[r.muid])
            if pf is None:
                continue
            ev = pts = np.nan
            if cl is not None:
                z = value(market, side, ln, pr, {"line": R.own_line(market, side, cl.point), "price": R.own_price(market, side, cl), "other": float(cl.price2 if side in ("home", "over") else cl.price1)})
                if z:
                    ev, pts = 100 * z["ev"], z["points"]
            out.append({"gid": r.muid, "date": r.game_day, "side": side, "line": ln, "price": pr, "profit": pf, "clv": pts, "ev": ev, "signal": r.signal, "picked": r.side == side, "flagged": bool(r.qualifies),
                        "lead": (r.tip - e.ts).total_seconds() / 3600, "neutral": int(float(r.neutral)), "run": r.run})
    d = pd.DataFrame(out)
    d["lead_bin"] = pd.cut(d.lead, [0, 12, 36, 1e4], labels=["u12", "12-36", "36+"]).astype(str)
    if market == "spread":
        d["a"] = np.where(d.line <= 0, "favorite", "underdog")
        d["site"] = np.where(d.neutral == 1, "neutral", np.where(d.side == "home", "home", "road"))
        d["size"] = pd.cut(d.line.abs(), [-1, 6.5, 12, 99], labels=["s", "m", "l"]).astype(str)
    else:
        d["a"], d["site"] = d.side, d.date.str[:7]
        d["size"] = pd.cut(d.line, A.TOTAL_BINS, labels=A.TOTAL_NAMES).astype(str)
    return d


def controls(d, n=10000):
    b, pool = d[d.picked], d[~d.flagged]
    keys = [["a", "site", "size", "lead_bin"], ["a", "site", "size"], ["a", "size"]]
    groups = [{k: g.index.to_numpy() for k, g in pool.groupby(ks)} for ks in keys]
    draws, level = [], []
    for r in b.itertuples():
        for lv, (ks, g) in enumerate(zip(keys, groups)):
            i = g.get(tuple(getattr(r, k) for k in ks))
            if i is not None and len(i) >= 3:
                draws.append(rng.choice(i, n))
                level.append(lv)
                break
    m = np.array(draws)
    res = {"bets": len(b), "matched": len(m), "exact_cells": level.count(0), "control_sides": len(pool)}
    for col in ("profit", "clv", "ev"):
        val = pool[col].reindex(range(int(d.index.max()) + 1)).to_numpy()
        sim = np.nanmean(val[m], axis=0) * (100 if col == "profit" else 1)
        obs = b[col].mean() * (100 if col == "profit" else 1)
        res[{"profit": "roi_pct", "clv": "point_clv", "ev": "ev_vs_close_pct"}[col]] = {"model": obs, "controls_mean": sim.mean(), "controls_lo": np.percentile(sim, 2.5), "controls_hi": np.percentile(sim, 97.5), "p_controls_as_good": float((sim >= obs).mean())}
    return res


def information(d, market):
    """Does the signal add to what the market did next?  One row per game, home/over side.  Errors clustered by date."""
    h = d[d.side.isin(["home", "over"])].dropna(subset=["clv"]).copy()
    move = h.clv.to_numpy()                                         # points the close moved toward the home side / the over
    e = h.profit.to_numpy()
    out = {"games": len(h)}
    for nm, y in (("closing_move", move),):
        out["signal_predicts_closing_move"] = ols(y, h[["signal"]].to_numpy(), h.date)[0]
    mg = np.array([(fin[g][1] - fin[g][0] + l) if market == "spread" else (sum(fin[g]) - l) for g, l in zip(h.gid, h.line)])
    a, b = ols(mg, h[["signal"]].to_numpy(), h.date)[0], ols(mg, np.column_stack([h.signal, move]), h.date)
    out["result_vs_entry_on_signal"], out["result_vs_entry_on_signal_given_move"], out["result_vs_entry_on_move_given_signal"] = a, b[0], b[1]
    out["result_vs_close_on_signal"] = ols(mg - move, h[["signal"]].to_numpy(), h.date)[0]
    return out


def ols(y, X, cl):
    X = np.column_stack([np.ones(len(y)), X])
    XtX = np.linalg.inv(X.T @ X)
    b = XtX @ X.T @ y
    u = y - X @ b
    codes = pd.factorize(np.asarray(cl))[0]
    S = np.zeros((codes.max() + 1, X.shape[1]))
    np.add.at(S, codes, X * u[:, None])
    k = codes.max() + 1
    V = XtX @ (S.T @ S) @ XtX * k / (k - 1)
    se = np.sqrt(np.diag(V))
    return [{"slope": b[i], "se": se[i], "lo": b[i] - stats.t.ppf(.975, k - 1) * se[i], "hi": b[i] + stats.t.ppf(.975, k - 1) * se[i], "p": 2 * stats.t.sf(abs(b[i] / se[i]), k - 1)} for i in range(1, len(b))]


def movers(Q, book, market, hours=6, need=1.0):
    out = []
    sch = R.eligible("totals_v1", logs["totals_v1"]).drop_duplicates("muid", keep="last")
    for r in sch[sch.muid.isin(fin)].itertuples():
        q = Q.get((r.muid, book))
        if q is None:
            continue
        w = q[(q.status == IQ.VALID) & (q.ts < r.tip)]
        t = r.tip - pd.Timedelta(hours=hours)
        now = IQ.quote_at(q, t, r.tip)
        if w.empty or now is None or w.iloc[0].ts >= t:
            continue
        mv = now.point - w.iloc[0].point
        if abs(mv) < need:
            continue
        side = ("home" if mv < 0 else "away") if market == "spread" else ("over" if mv > 0 else "under")
        ln, pr = R.own_line(market, side, now.point), R.own_price(market, side, now)
        oc, pf = G.grade(market, side, ln, pr, *fin[r.muid])
        z = value(market, side, ln, pr, closing(market, r.muid, side, r.tip).get(book))
        out.append((r.game_day, oc, pf, z["points"] if z else np.nan, 100 * z["ev"] if z else np.nan))
    z = pd.DataFrame(out, columns=["d", "o", "p", "clv", "ev"])
    ci, _ = date_boot(z.p, z.d)
    return {"bets": len(z), "wins": int((z.o == "W").sum()), "losses": int((z.o == "L").sum()), "roi_pct": 100 * z.p.mean(), "roi_lo": ci[0], "roi_hi": ci[1], "point_clv": z.clv.mean(), "ev_vs_close_pct": z.ev.mean()}


ctl = {}
U = universe("spread_v1", SQ, "FanDuel")
ctl["spread_live"] = controls(U)
ctl["spread_information"] = information(U, "spread")
T = universe("totals_v1", EQ, "DraftKings")
ctl["totals_live"] = controls(T)
ctl["totals_information"] = information(T, "total")
f = U[U.picked]
ctl["spread_selection_mix"] = {"favorites_pct": 100 * float((f.a == "favorite").mean()), "favorites_in_control_pool_roi_pct": 100 * U[(~U.flagged) & (U.a == "favorite")].profit.mean(), "favorites_in_control_pool": int(((~U.flagged) & (U.a == "favorite")).sum()),
                               "model_favorites_roi_pct": 100 * f[f.a == "favorite"].profit.mean(), "model_favorites_clv": f[f.a == "favorite"].clv.mean(), "pool_favorites_clv": U[(~U.flagged) & (U.a == "favorite")].clv.mean()}
ctl["market_movement_benchmark"] = {"spread FanDuel": movers(SQ, "FanDuel", "spread"), "total FanDuel": movers(TQ, "FanDuel", "total")}

# historical controls: corrected walk-forward bets against non-selected sides of the same season, phase, role, site and size
h = pd.read_parquet(CACHE / "hist_B.parquet")
h["phase"] = np.where(h.date.dt.month >= 11, "early", "late")
parts = []
for s in (1, -1):
    z = h[["season", "phase", "signal", "mk", "actual", "neutral"]].copy()
    z["profit"] = np.where(s * (h.actual - h.mk) > 0, 100 / 110, np.where(h.actual == h.mk, 0.0, -1.0))
    z["a"] = np.where(h.mk == 0, "pick", np.where(np.sign(h.mk) == s, "fav", "dog"))
    z["site"] = np.where(h.neutral == 1, "n", "h" if s > 0 else "r")
    z["size"] = pd.cut(h.mk.abs(), [-1, 6.5, 12, 99], labels=["s", "m", "l"]).astype(str)
    z["picked"], z["flagged"] = (h.signal * s >= 1), h.signal.abs() >= 1
    parts.append(z)
z = pd.concat(parts, ignore_index=True)
ks = ["season", "phase", "a", "site", "size"]
pool = z[~z.flagged].groupby(ks).profit
b = z[z.picked]
cell = pd.concat([b.groupby(ks).profit.agg(["sum", "size"]), pool.mean().rename("c"), pool.var().rename("var"), pool.size().rename("cn")], axis=1).dropna()
exp, nb = (cell["size"] * cell.c).sum() / cell["size"].sum(), cell["size"].sum()
obs = cell["sum"].sum() / nb
se = np.sqrt(((cell["size"] * cell["var"]) + cell["size"] ** 2 * cell["var"] / cell.cn).sum()) / nb
ctl["spread_historical"] = {"bets": int(nb), "model_roi_pct": 100 * obs, "matched_control_roi_pct": 100 * exp, "difference": 100 * (obs - exp), "se": 100 * se, "z": (obs - exp) / se,
                            "by_season": {int(s): {"model": 100 * g["sum"].sum() / g["size"].sum(), "controls": 100 * (g["size"] * g.c).sum() / g["size"].sum()} for s, g in cell.groupby(level=0)}}
save("controls", ctl)
if __name__ == "__main__":
    import json
    r2 = lambda o: {k: r2(x) for k, x in o.items()} if isinstance(o, dict) else (round(float(o), 3) if isinstance(o, (float, np.floating)) else o)
    print(json.dumps(r2(clv), indent=None).replace('"DraftKings close', '\n"DraftKings close').replace('}, "', '},\n "'))
    print(json.dumps(r2(timing)).replace('}, "', '},\n "'))
    print(json.dumps(r2(ctl)).replace('}, "', '},\n "'))
