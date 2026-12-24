"""Audit frozen v1 logs and replay v2 separately. No updates to any production records."""
from pathlib import Path
import pandas as pd
import numpy as np
from .features import BOX, RATINGS, design, unique
from .estimator import score

ET = "America/New_York"
PROTOCOL = pd.Timestamp("2026-12-22T05:00:00Z")
# First saved prediction, irrespective of its direction, per unique event.
def original(p):
    p = p.loc[(p.kind=="prospective") & (p.model=="frozen_v1")].dropna(subset=["espn_id"]).copy()
    p["run"] = pd.to_datetime(p.run_ts_utc, utc=True, errors="coerce")
    p["tip"] = pd.to_datetime(p.tip_utc, utc=True, errors="coerce")
    p = p[np.isfinite(p.signal) & (p.run < p.tip)].sort_values("run", kind="stable")
    return p.drop_duplicates("espn_id").copy()


def valid_quote(line, over, under):
    return line.between(80,250) & over.abs().between(100,500) & under.abs().between(100,500)


def quotes(p, lines, gameday=False):
    """First complete two-sided DK quote following the signal and strictly before tip."""
    q = lines[lines.observed.eq("pre_tip") & lines.provider.isin(["DraftKings","Draft Kings"])]
    q = q.merge(p[["espn_id","run","tip"]], on="espn_id", validate="m:1")
    dt = pd.to_datetime(q.obs_ts_utc, utc=True, errors="coerce")
    ok = (dt >= q.run) & (dt < q.tip) & valid_quote(q.total, q.over_odds, q.under_odds)
    if gameday:
        morning = q.tip.dt.tz_convert(ET).dt.normalize() + pd.Timedelta(hours=5)
        ok &= dt >= morning
    q = q.assign(observed_at=dt).loc[ok].sort_values("observed_at",kind="stable").drop_duplicates("espn_id")
    return q[["espn_id","total","over_odds","under_odds","open_total","open_over","open_under","observed_at"]].rename(
        columns={"total":"entry","over_odds":"entry_over","under_odds":"entry_under",
                 "open_total":"seen_open","open_over":"seen_over","open_under":"seen_under"})


def read(folder, name):
    return pd.read_csv(Path(folder)/(name+".csv"), dtype={"espn_id":str})


def audit_live(folder):
    p = read(folder,"predictions")
    orig = original(p)
    results = read(folder, "finals_espn").sort_values("obs_ts_utc").drop_duplicates("espn_id",keep="last")
    results = results[results.status.eq("STATUS_FINAL")].dropna(subset=["away_pts","home_pts"])
    finals = results.assign(total=results.away_pts+results.home_pts)[["espn_id","gid","total"]]
    base = orig.merge(finals,on="espn_id",validate="1:1")
    lines = read(folder,"lines")
    post = lines[lines.observed.eq("post_game") & lines.provider.isin(["DraftKings","Draft Kings"])]
    post = post.sort_values("obs_ts_utc").drop_duplicates("espn_id",keep="last")
    post = post[["espn_id","open_total","open_over","open_under","close_total","close_over","close_under"]]
    base = base.merge(post,on="espn_id",how="left",validate="1:1")
    base["cohort"] = np.where(base.run >= PROTOCOL,"protocol","earlier")
    base["date"] = base.tip.dt.tz_convert(ET).dt.tz_localize(None).dt.normalize()
    base["v1"] = base.signal
    live = base.merge(quotes(base,lines),on="espn_id",how="left",validate="1:1")
    morning = base.merge(quotes(base,lines,True),on="espn_id",how="left",validate="1:1")
    return live, morning, p


def forward_frame(folder, p, cutoff=None):
    """Rebuild D1 histories using stable ESPN IDs. Latest corrected box per side by default.
    A cutoff excludes box records fetched later. Snapshot dates are not fetch timestamps.
    """
    b = read(folder,"box_scores")
    if cutoff is not None:
        b = b[pd.to_datetime(b.obs_ts_utc,utc=True) <= pd.Timestamp(cutoff)]
    b = b.sort_values("obs_ts_utc").drop_duplicates(["espn_id","home_away"],keep="last")
    b = b.rename(columns={"to_total":"to"})
    past = p.loc[p.kind=="reconstruction"].dropna(subset=["espn_id"])
    games = pd.concat([original(p),past],ignore_index=True).drop_duplicates("espn_id")
    ids = pd.read_csv(Path(folder).parent/"processed/team_map.csv",dtype=str).set_index("team").espn_team_id
    games = games[["espn_id","game_date","neutral","team1_away","team2_home","season","muid"]].copy()
    games = games.rename(columns={"game_date":"date","team1_away":"team1","team2_home":"team2"})
    games["date"] = pd.to_datetime(games.date)
    games = games.drop_duplicates(["season","muid"])
    # Use schedule names for ratings and ESPN IDs for season-to-date history. This avoids
    # name drift, including a change of orientation for a neutral game in the forward log.
    ratings = read(folder,"rating_history")
    ratings["snapshot"] = pd.to_datetime(ratings.snapshot)
    unique(ratings,["snapshot","team"])
    for i in (1,2):
        
        name = f"team{i}"
        asof = f"t{i}_tm_asof"
        games[asof] = games.date-pd.Timedelta(days=1)
        rr = ratings.rename(columns={"team":name,"snapshot":asof,**{
            k:f"t{i}_tm_{k}" for k in ("adjoe","adjde","adjt")}})
        games = games.merge(rr[[name,asof]+[c for c in RATINGS if c.startswith(f"t{i}_")]],
                            on=[name,asof],how="left",validate="m:1")
        games[name] = games[name].map(ids)
        team = b[["espn_id","team_id","periods","date"]+BOX].copy()
        team["team_id"] = team.team_id.astype(int).astype(str)
        team = team.rename(columns={k:f"t{i}_{k}" for k in team if k!="espn_id"})
        games = games.merge(team,left_on=["espn_id",name],right_on=["espn_id",f"t{i}_team_id"],
                            how="left",validate="1:1")
    games["overtimes"] = games.t1_periods-2
    ok = ((games.t1_periods==games.t2_periods) & (pd.to_datetime(games.t1_date)==games.date)
          & (pd.to_datetime(games.t2_date)==games.date))
    games.loc[~ok,"overtimes"] = np.nan
    # Eligibility is based on schedule identities. Missing boxes suppress future updates only.
    games = games.dropna(subset=["team1","team2"]).copy()
    return games.reset_index(drop=True)


def replay(folder, morning, p, model):
    # Retrospective only. The bulk backfill of boxes cannot pass a real-time receipt test.
    games = forward_frame(folder,p)
    x, valid = design(games)
    pool = morning[morning.entry.notna() & morning.seen_open.between(80,250) &
                   morning.close_total.between(80,250)].copy()
    games["rownum"] = games.index
    pool = pool.merge(games[["espn_id","date","rownum"]],on=["espn_id","date"],validate="1:1")
    pool = pool.loc[pool.rownum.isin(x.dropna().index)].reset_index(drop=True)
    z = x.loc[pool.rownum].reset_index(drop=True)
    pred = score(model,z,pool.seen_open)
    pool["open_total"] = pool.seen_open
    pool["open_over"], pool["open_under"] = pool.seen_over, pool.seen_under
    return pd.concat([pool,pred],axis=1), dict(merged_boxes=len(games), invalid_box_updates=int((~valid).sum()),
                                              morning_quotes=int(morning.entry.notna().sum()), replay_rows=len(pool))

