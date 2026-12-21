"""Section 6: independent reproduction of the historical spread backtests.

Own implementation: nothing is imported from src/spread_study.py, src/spread_factors_study.py or audit/core.py.  Those are only
run afterwards as a cross-check of the signals.

  A  original table, models trained on the original table
  B  corrected table, models trained on the corrected table
  C  models trained on the original table, scored and graded on the corrected table

Corrected table: CollegeBasketballData (CBBD) lines rebuilt from the raw JSON by team identity.  The raw SBR season files are not
in the private backup and their site is not reachable from here, so SBR lines come from the stored original table, with every
reused record removed.  Games the original matcher left out therefore use CBBD where the earlier audit could use SBR.
"""
import collections
import glob
import json

import numpy as np
import pandas as pd

from ia_common import CACHE, OUT, PRIV, RAW, ROOT, date_boot, save, wilson

V1 = json.loads((ROOT / "frozen/v1/model.json").read_text())
SPREAD = json.loads((ROOT / "frozen/spread_v1/model.json").read_text())
ALPHA, FIRST_TEST = SPREAD["ridge_alpha"], 2019
RATES = ["o_3par", "o_3p_pct", "o_2p_pct", "o_ftr", "o_ft_pct", "o_tov", "o_orb", "o_ast", "d_3par", "d_3p_pct", "d_ftr", "d_tov", "d_orb", "d_stl", "d_blk", "d_foul"]
CROSS = [("o_3par", "d_3par"), ("o_tov", "d_tov"), ("o_orb", "d_orb"), ("o_ftr", "d_ftr")]
PAY = 100 / 110
_g = None


def games():
    global _g
    if _g is None:
        _g = pd.read_parquet(ROOT / "data/processed/games.parquet")
        _g["date"] = pd.to_datetime(_g.date).dt.normalize()
    return _g


def cbbd():
    rows = []
    for path in sorted(glob.glob(str(RAW / "cbbd/lines/20*.json"))):
        if "2027" in path:
            continue
        for x in json.load(open(path)):
            if x.get("homeScore") is None or x.get("awayScore") is None:
                continue
            ls = [l for l in x.get("lines") or [] if l.get("spread") is not None]
            if not ls:
                continue
            op = [l["spreadOpen"] for l in ls if l.get("spreadOpen") is not None]
            rows.append((x["gameId"], x["season"], x["startDate"], x["homeTeam"], x["awayTeam"], x["homeScore"], x["awayScore"], float(np.median([l["spread"] for l in ls])),
                         float(np.median(op)) if op else np.nan, len(ls)))
    d = pd.DataFrame(rows, columns=["src", "season", "start", "home", "away", "hs", "as_", "home_spread", "home_open", "books"]).drop_duplicates("src")
    d["date"] = pd.to_datetime(d.start).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    return d


def match_cbbd(d):
    """Names are learned from games whose date and score pair are unique on both sides, then every record is matched on
    both team names, date (same day first, then one day either side) and the exact score.  One record, one game."""
    g = games()[["season", "muid", "date", "team1", "team2", "t1_pts", "t2_pts"]].dropna()
    k = lambda f, a, b: list(zip(f.date, f[[a, b]].min(axis=1), f[[a, b]].max(axis=1)))
    g, d = g.assign(k=k(g, "t1_pts", "t2_pts")), d.assign(k=k(d, "hs", "as_"))
    u = g[~g.k.duplicated(keep=False)].merge(d[~d.k.duplicated(keep=False)], on="k", suffixes=("", "_s"))
    votes = collections.defaultdict(collections.Counter)
    for r in u.itertuples():
        if r.hs == r.as_:
            continue
        a, b = (r.team2, r.team1) if r.hs == r.t2_pts else (r.team1, r.team2)
        votes[r.home][a] += 1
        votes[r.away][b] += 1
    names = {n: c.most_common(1)[0][0] for n, c in votes.items() if c.most_common(1)[0][1] >= 2 and c.most_common(1)[0][1] / sum(c.values()) >= .9}
    d = d.assign(h=d.home.map(names), a=d.away.map(names)).dropna(subset=["h", "a"])
    index = {}
    for r in g.itertuples():
        index.setdefault((r.date, frozenset((r.team1, r.team2))), []).append(r)
    used, out, conflicts = set(), [], 0
    for shift in (0, -1, 1):
        for r in d[~d.src.isin([o["src"] for o in out])].itertuples():
            for x in index.get((r.date + pd.Timedelta(days=shift), frozenset((r.h, r.a))), []):
                if (x.season, x.muid) in used:
                    continue
                home_is_2 = r.h == x.team2
                if (r.hs, r.as_) != ((x.t2_pts, x.t1_pts) if home_is_2 else (x.t1_pts, x.t2_pts)):
                    conflicts += 1
                    continue
                used.add((x.season, x.muid))
                s = -1 if home_is_2 else 1
                out.append({"season": x.season, "muid": x.muid, "src": r.src, "cbbd_new": s * r.home_spread, "cbbd_open": s * r.home_open, "books_new": r.books, "shift": shift})
                break
    return pd.DataFrame(out), names, conflicts


def corrected():
    cache = CACHE / "closing_spreads_independent.parquet"
    o = pd.read_parquet(RAW / "spreads/closing_spreads.parquet")
    d = cbbd()
    m, names, conflicts = match_cbbd(d)
    t = o.merge(m, on=["season", "muid"], how="left").merge(games()[["season", "muid", "date", "t1_pts", "t2_pts"]], on=["season", "muid"])
    # a reused SBR record leaves the same score pair and the same favourite spread on two games within two days
    lo, hi = t[["t1_pts", "t2_pts"]].min(axis=1), t[["t1_pts", "t2_pts"]].max(axis=1)
    winner_line = np.where(t.t2_pts > t.t1_pts, t.sbr_margin, -t.sbr_margin)
    s = t.assign(lo=lo, hi=hi, w=winner_line)[t.sbr_margin.notna()].sort_values(["season", "lo", "hi", "w", "date"])
    grp = s.groupby(["season", "lo", "hi", "w"])
    near = (grp.date.diff().dt.days.abs() <= 2) | (grp.date.diff(-1).dt.days.abs() <= 2)
    sus = t.index.isin(near[near].index)
    owner = sus & t.cbbd_new.notna() & ((t.sbr_margin - t.cbbd_new).abs() <= 3)
    t["sbr_reused"] = sus & ~owner
    t["sbr_new"] = t.sbr_margin.where(~t.sbr_reused)
    t["market_new"] = t.sbr_new.fillna(t.cbbd_new)
    t["source_new"] = np.where(t.sbr_new.notna(), "sbr", np.where(t.cbbd_new.notna(), "cbbd", None))
    t.drop(columns=["date", "t1_pts", "t2_pts"]).to_parquet(cache, index=False)
    old_cbbd_wrong = t.cbbd_margin.notna() & (t.cbbd_new.isna() | ((t.cbbd_margin - t.cbbd_new).abs() > 1e-9))
    stats = {"cbbd_records_with_line": len(d), "cbbd_names_mapped": len(names), "cbbd_score_conflicts": conflicts, "cbbd_matched": len(m),
             "original_with_line": int(t.market_margin.notna().sum()), "corrected_with_line": int(t.market_new.notna().sum()),
             "original_line_removed": int((t.market_margin.notna() & t.market_new.isna()).sum()), "omitted_games_recovered": int((t.market_margin.isna() & t.market_new.notna()).sum()),
             "sbr_reuse_suspects": int(sus.sum()), "sbr_lines_rejected_as_reused": int(t.sbr_reused.sum()), "cbbd_original_line_not_confirmed": int(old_cbbd_wrong.sum()),
             "cbbd_original_moved_to_other_value": int((t.cbbd_margin.notna() & t.cbbd_new.notna() & ((t.cbbd_margin - t.cbbd_new).abs() > 1e-9)).sum()),
             "line_replaced": int((t.market_margin.notna() & t.market_new.notna() & ((t.market_margin - t.market_new).abs() > 1e-9)).sum()),
             "line_sign_changed": int((t.market_margin.notna() & t.market_new.notna() & (np.sign(t.market_margin) * np.sign(t.market_new) < 0)).sum())}
    by = t.groupby("season").apply(lambda x: pd.Series({"games": len(x), "original": int(x.market_margin.notna().sum()), "corrected": int(x.market_new.notna().sum()),
                                                        "removed": int((x.market_margin.notna() & x.market_new.isna()).sum()), "recovered": int((x.market_margin.isna() & x.market_new.notna()).sum())}), include_groups=False)
    stats["by_season"] = by.reset_index().to_dict("records")
    return t, stats


def features(g, lgm):
    f = {"tempo_diff": g.t2_tm_adjt - g.t1_tm_adjt, "ret_min_diff": g.t2_ret_min - g.t1_ret_min, "new_coach_diff": g.t2_new_coach - g.t1_new_coach}
    f["ret_min_diff_x_early"] = f["ret_min_diff"] * np.exp(-g[["t1_s_gp", "t2_s_gp"]].min(axis=1) / 6)
    for r in RATES:
        f[f"{r}_diff"] = g[f"t2_s_{r}"] - g[f"t1_s_{r}"]
    for o, d in CROSS:
        f["x_" + o[2:]] = (g[f"t2_s_{o}"] - lgm[o]) * (g[f"t1_s_{d}"] - lgm[d]) - (g[f"t1_s_{o}"] - lgm[o]) * (g[f"t2_s_{d}"] - lgm[d])
    return pd.DataFrame(f)


def table(t, new):
    """Eligible games with reasons for every exclusion.  Same rules as the study, applied without looking at results."""
    cols = {"sbr": "sbr_new" if new else "sbr_margin", "cbbd": "cbbd_new" if new else "cbbd_margin", "mk": "market_new" if new else "market_margin", "src": "source_new" if new else "spread_source"}
    x = games().merge(t[["season", "muid", *{*cols.values()}] + (["cbbd_open"] if new else [])], on=["season", "muid"])
    x = x[x.season > 2015].reset_index(drop=True)
    x["mk"], x["source"] = x[cols["mk"]], x[cols["src"]]
    x["actual"] = x.t2_pts - x.t1_pts
    torvik = x.pre_t2_pts - x.pre_t1_pts
    x["torvik"] = torvik
    f = features(x, V1["lgm"])
    clash = x[cols["sbr"]].notna() & x[cols["cbbd"]].notna() & ((x[cols["sbr"]] - x[cols["cbbd"]]).abs() > 3)
    sus = (np.sign(torvik) != np.sign(x.mk)) & (torvik.abs() >= 4) & (x.mk.abs() >= 4)
    x["excluded"] = np.select([x.actual.isna(), x.mk.isna(), clash, sus, f.isna().any(axis=1)], ["no_final", "no_line", "sources_differ_by_3+", "line_on_wrong_team_suspected", "missing_feature"], "")
    x = pd.concat([x[["season", "muid", "date", "team1", "team2", "neutral", "game_type", "overtimes", "mk", "source", "actual", "torvik", "excluded", "day_of_season", "t1_ret_min", "t2_ret_min",
                      "t1_new_coach", "t2_new_coach", "t1_s_gp", "t2_s_gp", "t1_tm_barthag", "t2_tm_barthag"] + (["cbbd_open"] if new else [])], f], axis=1)
    return x, list(f.columns)


def ridge(train, cols, alpha=ALPHA, y=None):
    m, s = train[cols].mean(), train[cols].std().replace(0, 1)
    z = ((train[cols] - m) / s).to_numpy()
    y = (train.actual - train.mk).to_numpy() if y is None else y
    return m, s, np.linalg.solve(z.T @ z + alpha * np.eye(len(cols)), z.T @ (y - y.mean()))


def walk(score, train, cols, alpha=ALPHA, first=FIRST_TEST):
    out = []
    for season in range(first, 2027):
        tr, te = train[train.season < season], score[score.season == season].copy()
        assert tr.season.max() < season
        m, s, b = ridge(tr, cols, alpha)
        te["signal"] = ((te[cols] - m) / s).to_numpy() @ b
        out.append(te)
    return grade(pd.concat(out))


def grade(x):
    x["side"] = np.sign(x.signal)
    x["cover"] = x.side * (x.actual - x.mk)
    x["result"] = np.sign(x.cover)
    x["profit"] = np.where(x.result > 0, PAY, np.where(x.result < 0, -1.0, 0.0))
    return x


def rec(b, boot=4000):
    w, l, p = int((b.result > 0).sum()), int((b.result < 0).sum()), int((b.result == 0).sum())
    if w + l == 0:
        return {"bets": p}
    ci, _ = date_boot(b.profit, b.date, boot)
    lo, hi = wilson(w, w + l)
    return {"bets": w + l + p, "wins": w, "losses": l, "pushes": p, "win_pct": 100 * w / (w + l), "win_lo": lo, "win_hi": hi, "units": b.profit.sum(), "roi_pct": 100 * b.profit.mean(),
            "roi_lo": ci[0], "roi_hi": ci[1]}


def cross_check(t):
    """Signals from the repository's own study code on the original table, against this implementation."""
    import sys
    sys.path.insert(0, str(ROOT / "audit"))
    import core
    _, _, c, fc = core.frames(RAW / "spreads/closing_spreads.parquet")
    return core.walk(c, fc)[["season", "muid", "signal"]]


if __name__ == "__main__":
    t, stats = corrected()
    print(json.dumps({k: v for k, v in stats.items() if k != "by_season"}, indent=1)); print(pd.DataFrame(stats["by_season"]).to_string())
    xo, cols = table(t, False)
    xn, _ = table(t, True)
    eo, en = xo[xo.excluded == ""], xn[xn.excluded == ""]
    runs = {"A": walk(eo, eo, cols), "B": walk(en, en, cols), "C": walk(en, eo, cols)}
    ref = cross_check(t).merge(runs["A"][["season", "muid", "signal"]], on=["season", "muid"], how="outer", suffixes=("_repo", "_ind"), indicator=True)
    chk = {"rows_repo": int((ref._merge != "right_only").sum()), "rows_independent": int((ref._merge != "left_only").sum()), "max_abs_signal_difference": float((ref.signal_repo - ref.signal_ind).abs().max())}
    print(chk)
    out = {"matching": stats, "cross_check_with_repository_code": chk, "published": {"A": [3621, 3068, 54], "B": [2945, 2508, 47], "C": [3884, 3362, 60]}, "runs": {}}
    for k, s in runs.items():
        src = xo if k == "A" else xn
        q = s[s.signal.abs() >= 1]
        out["runs"][k] = {"eligible": len(s), "all": rec(q, 10000), "half_point": rec(s[s.signal.abs() >= .5]), "one_and_half": rec(s[s.signal.abs() >= 1.5]), "seasons": []}
        for y, b in q.groupby("season"):
            a = src[src.season == y]
            out["runs"][k]["seasons"].append({"season": int(y), "games": len(a), "matched": int(a.mk.notna().sum()), "eligible": int((a.excluded == "").sum()),
                                              "excluded": a[a.excluded != ""].excluded.value_counts().to_dict(), "feature_coverage_pct": 100 * float(a[cols].notna().all(axis=1).mean()),
                                              "training_games": int(((eo if k in "AC" else en).season < y).sum()), **rec(b)})
        r = out["runs"][k]["all"]
        print(k, len(s), r["wins"], r["losses"], r["pushes"], round(r["win_pct"], 2), round(r["units"], 1), round(r["roi_pct"], 2), round(r["roi_lo"], 2), round(r["roi_hi"], 2), " published", out["published"][k])
        print("   ", [(z["season"], f"{z['wins']}-{z['losses']}-{z['pushes']}", round(z["roi_pct"], 1)) for z in out["runs"][k]["seasons"]])
        s.to_parquet(CACHE / f"hist_{k}.parquet", index=False)
    xn.to_parquet(CACHE / "hist_table_corrected.parquet", index=False)
    xo.to_parquet(CACHE / "hist_table_original.parquet", index=False)
    save("historical", out)
