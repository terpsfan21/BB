"""Build an as-of slate from the BB logger. No results file is read by this module."""
from pathlib import Path
import gzip
import hashlib
import io
import json
import datetime
import numpy as np
import pandas as pd
from ..features import BOX, RATINGS, design, unique

ET = "America/New_York"
ALIASES = {
    "Arkansas Little Rock": "Little Rock", "College of Charleston": "Charleston",
    "Detroit": "Detroit Mercy", "Houston Baptist": "Houston Christian",
    "IPFW": "Purdue Fort Wayne", "Fort Wayne": "Purdue Fort Wayne", "IUPUI": "IU Indy",
    "LIU Brooklyn": "LIU", "Louisiana Lafayette": "Louisiana",
    "North Carolina St.": "N.C. State", "St. Francis PA": "Saint Francis",
    "Dixie St.": "Utah Tech", "Texas A&M Commerce": "East Texas A&M",
}


def utc(v):
    ts = pd.Timestamp(v)
    if ts.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return ts.tz_convert("UTC")


def times(series):
    s = series.astype("string")
    if not s.dropna().str.contains(r"(?:Z|[+-]\d\d:?\d\d)$").all():
        raise ValueError("Unzoned input timestamp")
    return pd.to_datetime(s, utc=True, format="mixed", errors="raise")


def read(path, hashes):
    body = path.read_bytes()
    hashes[path.name] = hashlib.sha256(body).hexdigest()
    return pd.read_csv(io.BytesIO(body), dtype={"espn_id":str, "espn_team_id":str,
                                                "team_id":str, "opp_id":str})


def day_of(now):
    return now.tz_convert(ET).tz_localize(None).normalize()


def prior_boxes(b, day, now, teams):
    # Filter before deduplicating so a later stat revision cannot erase a prior version.
    b = b.copy()
    b["obs"] = times(b.obs_ts_utc)
    b["date"] = pd.to_datetime(b.date,format="%Y-%m-%d")
    b = b[(b.obs<=now) & (b.date<day) & (b.date>="2026-11-01")].copy()
    b = b[b.team_id.isin(teams) & b.opp_id.isin(teams)]
    unique(b, ["espn_id","home_away","obs"])
    b = b.sort_values("obs").drop_duplicates(["espn_id","home_away"], keep="last")
    b = b.rename(columns={"to_total":"to"})
    a,h = [b[b.home_away.eq(c)].set_index("espn_id") for c in ("away","home")]
    idx = a.index.intersection(h.index)
    a,h = a.loc[idx],h.loc[idx]
    ok = (a.team_id.eq(h.opp_id) & h.team_id.eq(a.opp_id) & a.periods.eq(h.periods)
          & a.date.eq(h.date) & a.team_id.ne(h.team_id) & (a.periods>=2))
    out = pd.DataFrame(dict(team1=a.team_id, team2=h.team_id, season=2027, muid=idx,
                            date=a.date, neutral=a.neutral, overtimes=a.periods-2),index=idx)
    for i,t in enumerate([a,h],1):
        for k in BOX:
            out[f"t{i}_{k}"] = pd.to_numeric(t[k],errors="coerce")
    return out[ok].reset_index(drop=True)


def ratings(folder, day, now, hashes):
    # File timestamp identifies the request minute, not a receipt. Live mode also gates
    # on observing these exact bytes before the slate cutoff (journal receipt).
    files = sorted((folder/"ratings_current").glob(f"{day:%Y%m%d}T????Z*.json.gz"))
    earliest = (day.tz_localize(ET) + pd.Timedelta(hours=5)).tz_convert("UTC")
    for path in files:
        stamp = utc(datetime.datetime.strptime(path.name[:14],"%Y%m%dT%H%MZ").replace(
            tzinfo=datetime.timezone.utc))
        if stamp < earliest or stamp+pd.Timedelta(minutes=1)>now:
            continue
        body = path.read_bytes()
        digest = hashlib.sha256(body).hexdigest()
        hashes[path.name] = digest
        rows = json.loads(gzip.decompress(body))
        if len(rows)<300:
            raise ValueError("Incomplete ratings archive")
        frame = pd.DataFrame([(ALIASES.get(r[1],r[1]),r[4],r[6],r[44]) for r in rows],
                             columns=["team","adjoe","adjde","adjt"])
        unique(frame,["team"])
        for k in ["adjoe","adjde","adjt"]:
            frame[k] = pd.to_numeric(frame[k],errors="coerce")
        return frame, digest, stamp
    raise ValueError("Waiting for today's archived ratings")


def offers(q, now):
    q = q[q.provider.isin(["DraftKings","Draft Kings"]) & q.observed.eq("pre_tip")
          & q.source.eq("espn")].copy()
    q["obs"] = times(q.obs_ts_utc)
    q = q[q.obs<=now].dropna(subset=["espn_id"])
    unique(q,["espn_id","obs"])
    # Never fall back from a newer broken quote to an older favorable one.
    cols = ["espn_id","total","over_odds","under_odds","open_total","obs","book_last_update"]
    return q.sort_values("obs").drop_duplicates("espn_id",keep="last")[cols]


def assemble(root, now):
    root = Path(root)
    folder = root/"forward"
    hashes = {}
    day = day_of(now)
    if not pd.Timestamp("2026-11-01")<=day<=pd.Timestamp("2027-04-14"):
        raise ValueError("Wrong season or outside research window")
    p = read(folder/"predictions.csv",hashes)
    p = p[p.kind.eq("prospective") & p.season.eq(2027) & p.model.eq("frozen_v1")].copy()
    p["run"] = times(p.run_ts_utc)
    p["tip"] = times(p.tip_utc)
    p = p[(p.run<=now) & p.espn_id.notna()].sort_values("run")
    p = p.drop_duplicates("espn_id",keep="last")
    p = p[p.game_date.eq(day.strftime("%Y-%m-%d"))].copy()
    if p.empty:
        raise ValueError("No scheduled events with ESPN IDs today")
    tip_day = p.tip.dt.tz_convert(ET).dt.tz_localize(None).dt.normalize()
    if p.tip.isna().any() or not tip_day.eq(day).all():
        raise ValueError("Missing or mismatched scheduled tip")
    deadline = min(p.tip.min(), day.tz_localize("UTC")+pd.Timedelta(hours=16))
    p = p[p.tip>now].reset_index(drop=True)
    if p.empty:
        raise ValueError("No pre-tip events remain today")
    ids = read(root/"processed/team_map.csv",hashes)
    unique(ids,["espn_team_id"])
    unique(ids,["team"])
    team_id = ids.set_index("team").espn_team_id
    b = prior_boxes(read(folder/"box_scores.csv",hashes),day,now,team_id.values)
    r, digest, stamp = ratings(folder,day,now,hashes)
    if stamp>=deadline:
        raise ValueError("Ratings collected too late")
    current = pd.DataFrame(dict(season=2027, muid=p.espn_id, date=day, neutral=p.neutral))
    for i,c in enumerate(["team1_away","team2_home"],1):
        current[f"team{i}"] = p[c].map(team_id)
        current[f"t{i}_tm_asof"] = day-pd.Timedelta(days=1)
        for k in ("adjoe","adjde","adjt"):
            current[f"t{i}_tm_{k}"] = p[c].map(r.set_index("team")[k])
    if not current.neutral.isin([0,1]).all():
        raise ValueError("Invalid neutral flag")
    all_games = pd.concat([b,current],ignore_index=True)
    x, valid = design(all_games)
    x = x.tail(len(current)).reset_index(drop=True)
    valid_b = b.loc[valid.iloc[:len(b)].to_numpy()]
    count = pd.concat([valid_b.team1,valid_b.team2]).value_counts()
    p["min_boxes"] = pd.concat([current[c].map(count).fillna(0) for c in ["team1","team2"]],axis=1).min(axis=1)
    p["ratings_ok"] = np.isfinite(current[RATINGS]).all(axis=1)
    for name in RATINGS:
        low,high = (40,110) if name.endswith("adjt") else (50,180)
        p["ratings_ok"] &= current[name].between(low,high)
    q = offers(read(folder/"lines.csv",hashes), now)
    p = p.merge(q,how="left",on="espn_id",validate="1:1")
    audit = dict(files=hashes, box_games=len(b), valid_boxes=len(valid_b),
                 ratings_sha256=digest, request_minute=stamp.isoformat(), 
                 deadline_utc=deadline.isoformat(), source_date=str(day.date()))
    return p, x, audit

