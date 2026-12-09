"""Play-by-play factor test.  The plan, definitions and decision rule are in docs/PBP_TEST.md and
were committed before this script was run against any outcome.

  python3 src/pbp_factors.py discovery      seasons 2018..2022 only
  python3 src/pbp_factors.py validation     adds 2023..2026 (run only after discovery is committed)
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze as A      # noqa: E402
import phase2 as P2      # noqa: E402

PROC = os.path.join(ROOT, "data", "processed")
OUT = os.path.join(ROOT, "reports")
DISC = range(2018, 2023)
VALID = range(2023, 2027)
K = 4                    # shrink weight in games, as in the frozen model
MIN_GP = 3
HYPS = ["apl_off", "apl_def", "trans_off", "trans_def", "steal_start", "garb_ppp", "garb_pace", "stall",
        "late2", "h2_share", "trans_match", "blowout_garb"]


def team_games(seasons):
    """One row per team per game with the numerators and denominators of every measure."""
    rows = []
    for s in seasons:
        pp, gp = f"{PROC}/pbp_poss_{s}.parquet", f"{PROC}/pbp_games_{s}.parquet"
        if not os.path.exists(pp):
            continue
        p, g = pd.read_parquet(pp), pd.read_parquet(gp)
        g = g[(g.pbp_home_pts == g.home_final) & (g.pbp_away_pts == g.away_final) & (g.n_poss >= 100)]
        p = p[p.game_id.isin(g.game_id) & (p.period <= 2)].copy()
        for c in ("start_sec", "first_sec", "end_sec", "margin_start", "pts"):
            p[c] = p[c].astype(int)
        p["dur"] = (p.start_sec - p.first_sec).clip(lower=0)
        p["len"] = (p.start_sec - p.end_sec).clip(lower=0)
        am, h2 = p.margin_start.abs(), p.period == 2
        p["garb"] = h2 & (((am >= 20) & (p.start_sec <= 600)) | ((am >= 15) & (p.start_sec <= 300)) | ((am >= 10) & (p.start_sec <= 120)))
        aplok = p.start_sec > 30
        live = p.start_type.isin(["dreb", "steal"])
        d = pd.DataFrame({
            "game_id": p.game_id, "off_home": p.off_home, "n": 1,
            "apl_num": p.dur.where(aplok, 0), "apl_den": aplok.astype(int),
            "trans_num": (live & (p.dur <= 10)).astype(int),
            "steal_num": (p.start_type == "steal").astype(int),
            "pts": p.pts, "pts_c": p.pts.where(~p.garb, 0), "n_c": (~p.garb).astype(int),
            "sec_c": p["len"].where(~p.garb, 0), "sec": p["len"],
            "lead_num": p.dur.where(aplok & (p.margin_start >= 10), 0), "lead_den": (aplok & (p.margin_start >= 10)).astype(int),
            "close_num": p.dur.where(aplok & (am <= 5), 0), "close_den": (aplok & (am <= 5)).astype(int),
            "late2": p.pts.where(h2 & (p.end_sec <= 120), 0), "h2": p.pts.where(h2, 0),
        })
        a = d.groupby(["game_id", "off_home"]).sum().reset_index()
        o = a.rename(columns={c: "o_" + c for c in a.columns if c not in ("game_id", "off_home")})
        df = a.rename(columns={c: "d_" + c for c in a.columns if c not in ("game_id", "off_home")})
        df["off_home"] = ~df.off_home                         # the defence's row is the other team's offence
        t = o.merge(df, on=["game_id", "off_home"])
        t = t.merge(g[["game_id", "espn_id", "game_date", "home_id", "away_id"]], on="game_id")
        t["team_id"] = np.where(t.off_home, t.home_id, t.away_id)
        t["season"] = s
        t["date"] = pd.to_datetime(t.game_date)
        rows.append(t)
    return pd.concat(rows, ignore_index=True)


def season_to_date(t):
    """Shrunk season-to-date measures from each team's EARLIER games only."""
    t = t.sort_values(["season", "date", "game_id"]).reset_index(drop=True)
    # each ratio: (numerator columns, denominator columns)
    R = {
        "apl_off": (["o_apl_num"], ["o_apl_den"]), "apl_def": (["d_apl_num"], ["d_apl_den"]),
        "trans_off": (["o_trans_num"], ["o_n"]), "trans_def": (["d_trans_num"], ["d_n"]),
        "steal_start": (["o_steal_num", "d_steal_num"], ["o_n", "d_n"]),
        "ppp_all": (["o_pts", "d_pts"], ["o_n", "d_n"]), "ppp_c": (["o_pts_c", "d_pts_c"], ["o_n_c", "d_n_c"]),
        "pace_all": (["o_n", "d_n"], ["o_sec", "d_sec"]), "pace_c": (["o_n_c", "d_n_c"], ["o_sec_c", "d_sec_c"]),
        "apl_lead": (["o_lead_num"], ["o_lead_den"]), "apl_close": (["o_close_num"], ["o_close_den"]),
        "late2": (["o_late2", "d_late2"], ["one"]), "h2_share": (["o_h2", "d_h2"], ["o_pts", "d_pts"]),
    }
    t["one"] = 1
    out = t[["season", "espn_id", "team_id", "date", "off_home"]].copy()
    gk = [t.season, t.team_id]
    out["gp"] = t.groupby(gk).cumcount()
    for name, (nc, dc) in R.items():
        num, den = t[nc].sum(axis=1), t[dc].sum(axis=1)
        cn = num.groupby(gk).cumsum() - num                   # earlier games only
        cd = den.groupby(gk).cumsum() - den
        # league mean and typical per-game denominator from earlier DATES in the season
        day = pd.DataFrame({"season": t.season, "date": t.date, "num": num, "den": den, "one": 1}).groupby(["season", "date"]).sum()
        c = day.groupby(level=0).cumsum() - day
        lm = (c.num / c.den).rename("lm")
        dbar = (c.den / c.one).rename("dbar")
        j = t[["season", "date"]].join(pd.concat([lm, dbar], axis=1), on=["season", "date"])
        out[name] = (cn + K * j.dbar * j.lm) / (cd + K * j.dbar)
    out["garb_ppp"] = out.ppp_all - out.ppp_c
    out["garb_pace"] = (out.pace_all - out.pace_c) * 2400 / 2   # possessions per team per 40 minutes
    out["stall"] = out.apl_lead - out.apl_close
    out.loc[out.gp < MIN_GP, [c for c in out.columns if c not in ("season", "espn_id", "team_id", "date", "off_home", "gp")]] = np.nan
    return out


def game_features(sd):
    h, a = sd[sd.off_home], sd[~sd.off_home]
    m = h.merge(a, on=["season", "espn_id"], suffixes=("_h", "_a"))
    f = m[["season", "espn_id"]].copy()
    for c in ("apl_off", "apl_def", "trans_off", "trans_def", "steal_start", "garb_ppp", "garb_pace", "stall", "late2", "h2_share"):
        f[c] = m[c + "_h"] + m[c + "_a"]
    f["trans_match"] = m.trans_off_h * m.trans_def_a + m.trans_off_a * m.trans_def_h
    return f.drop_duplicates(["season", "espn_id"])


def load_games():
    g = pd.read_parquet(f"{PROC}/games.parquet")
    p2 = pd.read_parquet(f"{PROC}/p2_games.parquet")
    g = g.merge(p2.drop(columns=["espn_id"]), on=["season", "muid"], how="left")
    g = g[g.pre_total.notna() & g.pre_poss_stored.notna()].reset_index(drop=True)
    F, fam = A.build_features(g)
    allf = [c for v in fam.values() for c in v]
    g["err_open"] = g.total - g.open_total
    g.loc[(g.close_total - g.open_total).abs() > 15, ["err_open", "open_total"]] = np.nan
    gm = g[g.close_total.notna()]
    p, b = A.walk_forward(gm, F.loc[gm.index], gm.err_close, allf, "ridge")   # out-of-sample factor signal
    g["sig"] = (p - b).reindex(g.index)
    g["espn_id"] = g.espn_id.astype(str).str.replace(r"\.0$", "", regex=True)
    return g


def slopes(g, x, y, control=None):
    ok = g[y].notna() & x.notna() & (g[control].notna() if control else True)
    if ok.sum() < 300:
        return np.nan, np.nan, np.nan, int(ok.sum())
    d = g[ok]
    z = (x[ok] - x[ok].mean()) / x[ok].std()
    import statsmodels.api as sm
    X = pd.concat([z.rename("x"), pd.get_dummies(d.season, prefix="s", dtype=float)], axis=1)
    if control:
        X[control] = d[control]
    r = sm.OLS(d[y], X).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d.date)[0]})
    return r.params["x"], r.tvalues["x"], r.pvalues["x"], int(ok.sum())


def main(mode):
    seasons = list(DISC) + (list(VALID) if mode == "validation" else [])
    tg = team_games(seasons)
    f = game_features(season_to_date(tg))
    g = load_games()
    g = g[g.season.isin(seasons)].merge(f, on=["season", "espn_id"], how="left")
    g["blowout_garb"] = g.mkt_spread_abs * g.garb_ppp
    L = []
    def emit(s=""):
        print(s)
        L.append(s)
    emit(f"# Play-by-play factors: {mode} results\n")
    emit("Plan and definitions: docs/PBP_TEST.md (committed before these numbers existed).\n")
    cov = g.groupby("season").apply(lambda d: pd.Series({
        "games with a close": int(d.close_total.notna().sum()),
        "with play-by-play factors": int((d.close_total.notna() & d.apl_off.notna()).sum()),
        "with an opener too": int((d.err_open.notna() & d.apl_off.notna()).sum())}))
    emit("## Coverage\n")
    emit(cov.to_markdown() + "\n")
    rows = []
    for part, ss in (("discovery", DISC), ("validation", VALID)):
        d = g[g.season.isin(ss)]
        if not len(d):
            continue
        for h in HYPS:
            b, t, p, n = slopes(d, d[h], "err_close")
            bc, tc, pc, _ = slopes(d, d[h], "err_close", control="sig")
            bo, to, po, no = slopes(d, d[h], "err_open")
            rows.append({"part": part, "factor": h, "n": n, "slope_close": b, "t": t, "p": p,
                         "slope_given_v1_signal": bc, "t_given": tc, "n_open": no, "slope_open": bo, "t_open": to})
    R = pd.DataFrame(rows)
    for part in R.part.unique():
        m = R.part == part
        R.loc[m, "q_bh"] = A.bh(R.loc[m, "p"].values)
    emit("## Slopes (points of total per 1 SD of the factor; season fixed effects, date-clustered)\n")
    emit(R.round(3).to_markdown(index=False) + "\n")
    dz = R[R.part == "discovery"]
    passed = dz[dz.q_bh <= 0.10].factor.tolist()
    emit(f"Discovery factors passing a 10% false-discovery rate: {passed if passed else 'none'}\n")
    if mode == "validation":
        v = R[(R.part == "validation")].set_index("factor")
        dd = dz.set_index("factor")
        conf = [h for h in passed if np.sign(v.slope_close[h]) == np.sign(dd.slope_close[h]) and v.p[h] < 0.05]
        emit(f"Confirmed in validation (same sign, p < 0.05): {conf if conf else 'none'}\n")
    emit("## Per-season slopes against the close\n")
    ps = []
    for h in HYPS:
        r = {"factor": h}
        for s in seasons:
            d = g[g.season == s]
            ok = d.err_close.notna() & d[h].notna()
            if ok.sum() > 300:
                z = (d[h][ok] - d[h][ok].mean()) / d[h][ok].std()
                r[s] = np.polyfit(z, d.err_close[ok], 1)[0]
        ps.append(r)
    emit(pd.DataFrame(ps).round(3).to_markdown(index=False) + "\n")
    emit("## Correlation of each factor with the v1 signal and with Torvik's projected tempo\n")
    c = pd.DataFrame({"corr_v1_signal": [g[h].corr(g.sig) for h in HYPS],
                      "corr_projected_possessions": [g[h].corr(g.pre_poss_stored) for h in HYPS]}, index=HYPS)
    emit(c.round(3).to_markdown() + "\n")
    open(f"{OUT}/pbp_{mode}.md", "w").write("\n".join(L) + "\n")
    g[["season", "muid", "espn_id"] + HYPS].to_parquet(f"{PROC}/pbp_features_{mode}.parquet", index=False)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "discovery")
