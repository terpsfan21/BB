"""Challenge the V3 feature builder as a black box. Separate from independent fit."""
import numpy as np
import pandas as pd
from research_v3.openers.data import rating_features, calendar_features
from research_v3.basket.internal import cutoff, daily_state
from .fit import KEY, OUT, ROOT


def load_games():
    bounds = [("season", ">=", 2016), ("season", "<=", 2026)]
    games = pd.read_parquet("data/processed/games.parquet", filters=bounds)
    hemi = pd.read_parquet("data/processed/p2_games.parquet", filters=bounds,
                           columns=KEY+["open_total","h1_total","h2_total","venue_city","venue_state"])
    g = games.merge(hemi, on=KEY, how="left", validate="1:1")
    assert g.date.max() < pd.Timestamp("2026-12-24")
    return g


def challenge(g, day):
    """Delete rating values after D-4 and invalidate outcomes from D-3 onward."""
    v = g.copy()
    recent = v.date > day-pd.Timedelta(days=4)
    for side in ["t1","t2"]:
        mask = v[side+"_tm_asof"] > day-pd.Timedelta(days=4)
        v.loc[mask,[f"{side}_tm_{k}" for k in ["adjt","adjoe","adjde"]]] = np.nan
    v.loc[recent,["t1_pts","t2_pts","h1_total","h2_total","total"]] = [300,1,300,1,301]
    v.loc[recent,"overtimes"] = 99
    v.loc[:,["open_total","close_total","espn_open","espn_close","pre_total","retro_total"]] = -500
    yr = day.year
    this = v[v.season.eq(yr)].reset_index(drop=True)
    x = rating_features(this,4)
    box = cutoff(this,daily_state(this),4).add_prefix("box_")
    box["box_h2_share_proxy"] = box.box_h2_share_proxy.fillna(.53)
    # Calendar Elo uses prior seasons. Keep their historical game order intact.
    cal = calendar_features(v,4).loc[v.season.eq(yr)].reset_index(drop=True)
    extra = pd.concat([box,cal],axis=1)
    out = []
    for name, recomputed in [("x",x), ("extra",extra)]:
        archived = pd.read_parquet(ROOT/f"{name}.parquet")
        original = archived.loc[g.season.eq(yr),recomputed.columns].reset_index(drop=True)
        diff = (original-recomputed).abs().max(axis=1)
        same = this.date.eq(day)
        later = this.date.gt(day+pd.Timedelta(days=4))
        assert np.isfinite(recomputed.loc[same]).all().all()
        assert diff[same].max() < 1.e-8 and (diff[later]>1.e-5).any()
        out.append(dict(day=day, block=name, fixtures=same.sum(), columns=len(original.columns),
                        max_change=diff[same].max(), positive_control_changes=(diff[later]>1.e-5).sum()))
    return out


def run():
    g = load_games()
    tab = []
    for day in ["2024-02-10","2026-02-07"]:
        tab.extend(challenge(g,pd.Timestamp(day)))
    pd.DataFrame(tab).to_csv(OUT/"embargo.csv",index=False)


if __name__ == "__main__":
    run()
