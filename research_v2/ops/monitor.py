"""Coverage while blinded. One release after the prospective cutoff."""
import json
import numpy as np
import pandas as pd
from .inputs import read, times, utc
from .policy import START, UNBLIND, payout


def health(c):
    runs = c.execute("SELECT stamp,audit,attempts FROM runs ORDER BY id").fetchall()
    seen, failures, gaps = set(),0,{}
    for stamp,a,b in runs:
        audit = json.loads(a)
        if "failure" in audit:
            failures+=1
        for r in json.loads(b):
            if utc(stamp)>=START:
                seen.add(r["event"])
                if not r["scored"]:
                    gaps[r["reason"]] = gaps.get(r["reason"],0)+1
    locked = [json.loads(v) for v, in c.execute("SELECT body FROM locked WHERE eligible=1")]
    result = dict(runs=len(runs), failures=failures, attempted_events=len(seen),
                  locked_events=len(locked), failed_attempts=gaps, release=UNBLIND.isoformat(),
                  last_run=runs[-1][0] if runs else None)
    if locked:
        result.update(opener_unchanged=sum(r["entry_is_opener"] for r in locked),
                      predicted_move_mean=float(np.mean([r["move"] for r in locked])),
                      max_abs_move=float(np.max([abs(r["move"]) for r in locked])))
    return result


def paired(day, values):
    df = pd.DataFrame({"day":day,"v":values}).dropna()
    if not len(df):
        return {"n":0}
    a = df.groupby("day").v.agg(["sum","count"]).to_numpy()
    result = dict(n=len(df), dates=len(a), estimate=float(df.v.mean()))
    if len(a)>=10:
        b = np.random.default_rng(7027).integers(len(a),size=(5000,len(a)))
        sims = a[b].sum(axis=1)
        result["date_bootstrap_95"] = np.quantile(sims[:,0]/sims[:,1],[.025,.975]).tolist()
    return result


def release(c, root):
    now = pd.Timestamp.now(tz="UTC")
    if now<UNBLIND:
        raise ValueError("Results are embargoed until "+UNBLIND.isoformat())
    old = c.execute("SELECT audit FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if old and "release_results" in json.loads(old[0]):
        return json.loads(old[0])["release_results"]
    rows = [json.loads(v) for v, in c.execute("SELECT body FROM locked WHERE eligible=1")]
    if not rows:
        raise ValueError("No eligible forecasts")
    d = pd.DataFrame(rows)
    d["day"] = times(d.tip).dt.tz_convert("America/New_York").dt.date
    hashes = {}
    l = read(root/"forward/lines.csv",hashes)
    l = l[l.provider.isin(["DraftKings","Draft Kings"]) & l.observed.eq("post_game")
          & l.source.eq("espn")].copy()
    l["post"] = times(l.obs_ts_utc)
    l = l[l.post<UNBLIND].sort_values("post").drop_duplicates("espn_id",keep="last").set_index("espn_id")
    d = d.join(l[["close_total","post"]],on="event")
    close = d.close_total.where(d.close_total.between(80,250) & (d.post>=times(d.tip)))
    f = read(root/"forward/finals_espn.csv",hashes)
    f["observed"] = times(f.obs_ts_utc)
    f = f[f.observed<UNBLIND].sort_values("observed").drop_duplicates("espn_id",keep="last").set_index("espn_id")
    d = d.join(f[["away_pts","home_pts","status","observed"]],on="event")
    actual = (d.away_pts+d.home_pts).where(d.status.eq("STATUS_FINAL") & (d.observed>=times(d.tip)))
    yes = d.paper_side.ne("PASS") & actual.notna()
    units = pd.Series(np.nan,index=d.index)
    for i,r in d[yes].iterrows():
        side = 1 if r.paper_side=="OVER" else -1
        won = np.sign((actual[i]-r.line)*side)
        units.loc[i] = payout(r.over_odds if side>0 else r.under_odds) if won>0 else float(won)
    result = dict(locked=len(d), opener_unchanged=int(d.entry_is_opener.sum()),
                  missing_close=int(close.isna().sum()), missing_outcome=int(actual.isna().sum()),
                  secondary_opener_mae_delta=paired(d.day,(close-d.predicted_close).abs()-(close-d.open_total).abs()),
                  primary_vs_entry_mae_delta=paired(d.day,(close-d.predicted_close).abs()-(close-d.line).abs()),
                  finals_vs_entry_mae_delta=paired(d.day,(actual-d.predicted_total).abs()-(actual-d.line).abs()),
                  opener_brier=paired(d.day,((d.open_p-(actual>d.open_total))**2).where(
                      actual.notna() & actual.ne(d.open_total))),
                  pi90_coverage=paired(d.day,pd.Series([float(a<=v<=b) if pd.notna(v) else np.nan
                                                        for v,(a,b) in zip(actual,d.pi90)])),
                  paper_roi=paired(d.day,units), paper_candidates=int(d.paper_side.ne("PASS").sum()),
                  paper_signed_price_move=paired(d.day,((close-d.line)*d.paper_side.map({"OVER":1.,"UNDER":-1.}))),
                  source_hashes=hashes)
    with c:
        c.execute("INSERT INTO runs(stamp,audit,attempts) VALUES(?,?,?)",
                  (now.isoformat(),json.dumps({"release_results":result},allow_nan=False),"[]"))
    return result

