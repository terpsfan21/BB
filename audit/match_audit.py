"""Part 1 audit: trace the original matcher's source ids (decisions unchanged) and compare with the corrected table."""
import numpy as np
import pandas as pd

from common import PRIV, ORIG_SPREADS
import build_spreads as B
import build_spreads_v2 as V2

games = V2.load_games()
sbr, cbbd = pd.read_parquet(PRIV / "src_sbr.parquet"), pd.read_parquet(PRIV / "src_cbbd.parquet")

# ---- original matcher, traced
s0 = sbr.assign(fav_pts=np.where(sbr.spread_b < 0, sbr.pts_b, sbr.pts_a), dog_pts=np.where(sbr.spread_b < 0, sbr.pts_a, sbr.pts_b),
                spread=sbr.spread_b.abs())[["season", "date", "fav_pts", "dog_pts", "spread", "src_id"]]
c0 = cbbd.rename(columns={"pts_b": "home_pts", "pts_a": "away_pts", "spread_b": "home_spread"})[
    ["season", "date", "home_pts", "away_pts", "home_spread", "books", "src_id"]]
ts = B.attach(games, s0, ["fav_pts", "dog_pts"], ["fav_pts", "spread", "src_id"]).rename(columns={"src_id": "sbr_src"})
tc = B.attach(games, c0, ["home_pts", "away_pts"], ["home_pts", "home_spread", "books", "src_id"]).rename(columns={"src_id": "cbbd_src"})
g = games.merge(ts, on=["season", "muid"], how="left").merge(tc, on=["season", "muid"], how="left")
g["sbr_margin"] = np.where(g.fav_pts == g.t2_pts, g.spread, -g.spread); g.loc[g.spread.isna(), "sbr_margin"] = np.nan
g["cbbd_margin"] = np.where(g.home_pts == g.t2_pts, -g.home_spread, g.home_spread); g.loc[g.home_spread.isna(), "cbbd_margin"] = np.nan
stored = pd.read_parquet(ORIG_SPREADS)
chk = stored.merge(g[["season", "muid", "sbr_margin", "cbbd_margin"]], on=["season", "muid"], suffixes=("", "_t"))
same = (chk.sbr_margin.fillna(-999) == chk.sbr_margin_t.fillna(-999)).all() and (chk.cbbd_margin.fillna(-999) == chk.cbbd_margin_t.fillna(-999)).all()
print("traced original reproduces the stored table exactly:", bool(same))
orig = g[["season", "muid", "sbr_src", "cbbd_src", "sbr_margin", "cbbd_margin"]].copy()
orig["market_margin"] = orig.sbr_margin.fillna(orig.cbbd_margin)
orig["src"] = orig.sbr_src.fillna(orig.cbbd_src)
orig.to_parquet(PRIV / "original_traced.parquet", index=False)

new = pd.read_parquet(PRIV / "closing_spreads_corrected.parquet")
new["src"] = new.sbr_src.fillna(new.cbbd_src)
m = orig.merge(new, on=["season", "muid"], suffixes=("_o", "_n"))
rows = []
for tag in ("sbr", "cbbd"):
    col = f"{tag}_src"
    reuse = orig[orig[col].notna() & orig[col].duplicated(keep=False)]
    print(f"{tag}: source records given to more than one game by the original matcher: {reuse[col].nunique()} records, {len(reuse)} games")
    reuse.to_csv(PRIV / f"original_reused_{tag}.csv", index=False)
m["had_o"], m["had_n"] = m.market_margin_o.notna(), m.market_margin_n.notna()
both = m.had_o & m.had_n
m["line_changed"] = both & (m.market_margin_o != m.market_margin_n)
m["sign_flipped"] = both & (np.sign(m.market_margin_o) * np.sign(m.market_margin_n) < 0)
m["src_changed"] = both & (m.src_o != m.src_n)
m["reused_o"] = m.sbr_src_o.isin(orig.sbr_src[orig.sbr_src.duplicated(keep=False)].dropna()) | m.cbbd_src_o.isin(orig.cbbd_src[orig.cbbd_src.duplicated(keep=False)].dropna())
# per-source changes too (a game can keep its SBR line but change its CBBD line, which matters for the 3-point clash filter)
for tag in ("sbr", "cbbd"):
    o, n = m[f"{tag}_margin_o"], m[f"{tag}_margin_n"]
    m[f"{tag}_changed"] = o.notna() & n.notna() & (o != n)
    m[f"{tag}_lost"] = o.notna() & n.isna()
    m[f"{tag}_gained"] = o.isna() & n.notna()
t = m.groupby("season").agg(games=("muid", "size"), orig_matched=("had_o", "sum"), corrected_matched=("had_n", "sum"),
                            newly_matched=("had_n", lambda s: int((s & ~m.loc[s.index, "had_o"]).sum())),
                            removed=("had_o", lambda s: int((s & ~m.loc[s.index, "had_n"]).sum())),
                            reused_games=("reused_o", "sum"), line_changed=("line_changed", "sum"), sign_flipped=("sign_flipped", "sum"),
                            source_record_changed=("src_changed", "sum"),
                            sbr_changed=("sbr_changed", "sum"), sbr_lost=("sbr_lost", "sum"), sbr_gained=("sbr_gained", "sum"),
                            cbbd_changed=("cbbd_changed", "sum"), cbbd_lost=("cbbd_lost", "sum"), cbbd_gained=("cbbd_gained", "sum"))
t.loc["all"] = t.sum()
print(t.to_string())
print(new.groupby("season").tier.value_counts().unstack(fill_value=0).to_string())
for tag in ("sbr", "cbbd"):
    a = pd.read_parquet(PRIV / f"match_{tag}.parquet")
    print(tag, "tier x shift", a.groupby(["tier", "shift"]).size().to_dict())
    known = a[a.tier.isin(["A", "B"])].merge(games[["season", "muid", "neutral"]], on=["season", "muid"])
    print(tag, "source home side is team2: non-neutral", round(known[known.neutral == 0].b_is_t2.mean(), 4), "n", int((known.neutral == 0).sum()),
          "| neutral", round(known[known.neutral == 1].b_is_t2.mean(), 4), "| SBR N flag on non-neutral games", int(((known.vh_b == "N") & (known.neutral == 0)).sum()))
    q = pd.read_parquet(PRIV / f"quarantine_{tag}.parquet")
    print(tag, "quarantine by season", q.groupby(["season", "reason"]).size().unstack(fill_value=0).to_dict("index"))
m.to_parquet(PRIV / "match_comparison.parquet", index=False)
t.to_csv(PRIV / "match_audit_by_season.csv")
