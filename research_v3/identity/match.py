"""Historical event identity only. No score, line, price or inherited ESPN join."""
import json
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

KEY = ["season", "muid"]
SCHEDULE = KEY + ["date", "team1", "team2", "neutral"]
FIXTURE = ["season", "pair", "date"]
ET = "America/New_York"
SEASONS = range(2016, 2027)
ID_FIELDS = ["season", "game_id", "tip_utc", "home_id", "home", "away_id", "away"]


def files(folder):
    for season in SEASONS:
        matches = sorted(Path(folder).glob(f"{season}*.json"))
        if not matches:
            raise ValueError(f"Missing historical lines files for {season}")
        for path in matches:
            yield season, path


def schedule(path):
    d = pd.read_parquet(path, columns=SCHEDULE)
    d = d[d.season.isin(SEASONS)].reset_index(drop=True)
    if d.duplicated(KEY).any() or d.isna().any().any():
        raise ValueError("Invalid schedule key or identity metadata")
    return d


def events(folder):
    rows = []
    for season, path in files(folder):
        for row in json.loads(path.read_text()):
            if row["season"] != season:
                raise ValueError(f"Unexpected season in {path}")
            rows.append((season, row["gameId"], row["startDate"], row["homeTeamId"],
                         row["homeTeam"], row["awayTeamId"], row["awayTeam"]))
    d = pd.DataFrame(rows, columns=ID_FIELDS).drop_duplicates()
    if d.game_id.duplicated().any() or d.isna().any().any():
        raise ValueError("Conflicting CBBD game IDs or null identity metadata")
    d["tip_utc"] = pd.to_datetime(d.tip_utc, utc=True, format="mixed")
    ts = d.tip_utc.dt.tz_convert(ET)
    d["date"] = ts.dt.tz_localize(None).dt.normalize()
    return d


def attach_espn(e, folder):
    """Require direct source game ID plus both team IDs and scheduled UTC date."""
    fields = ["season", "game_id", "game_date", "home_id", "away_id", "espn_id"]
    pieces = []
    if folder:
        for season in range(2018, 2023):
            for path in sorted((Path(folder) / str(season)).glob("*.parquet")):
                if pq.ParquetFile(path).metadata.num_rows:
                    pieces.append(pd.read_parquet(path, columns=fields))
    if not pieces:
        return e.assign(espn_id=pd.NA, source_check="no_games_archive")
    p = pd.concat(pieces, ignore_index=True).drop_duplicates()
    p["collision"] = p.duplicated(["season", "game_id"], False) | p.duplicated("espn_id", False)
    p = p.drop_duplicates(["season", "game_id"])
    d = e.merge(p, on=["season", "game_id"], suffixes=("", "_pbp"), how="left", validate="1:1")
    present = d.game_date.notna()
    ok = (present & d.home_id.eq(d.home_id_pbp) & d.away_id.eq(d.away_id_pbp)
          & d.game_date.eq(d.tip_utc.dt.strftime("%Y-%m-%d")) & d.collision.eq(False)
          & d.espn_id.str.fullmatch(r"[1-9]\d{6,11}", na=False))
    d["source_check"] = "no_games_record"
    d.loc[present, "source_check"] = "source_conflict"
    d.loc[ok, "source_check"] = "confirmed"
    d.loc[~ok, "espn_id"] = pd.NA
    return d[list(e) + ["espn_id", "source_check"]]


def alias_table(path=None):
    names = pd.read_csv(path or Path(__file__).with_name("aliases.csv"))
    pieces = []
    for season in SEASONS:
        sel = names[names.first_season.le(season) & names.last_season.ge(season)].copy()
        if sel.cbbd_team_id.duplicated().any() or sel.cbbd_name.duplicated().any():
            raise ValueError("Alias overlap")
        pieces.append(sel.assign(season=season))
    return pd.concat(pieces, ignore_index=True)


def canonical(e, names):
    e = e.copy()
    for side in ["home", "away"]:
        d = names[["season", "cbbd_team_id", "cbbd_name", "team"]].rename(
            columns={"cbbd_team_id": side + "_id", "cbbd_name": side, "team": side + "_team"})
        e = e.merge(d, how="left", on=["season", side + "_id", side], validate="m:1")
    return e


def pairs(a, b):
    return ["|".join(sorted([x, y])) for x, y in zip(a, b)]


def match(g, e, names=None):
    """Strict exact joins first. Admit unique midnight offsets only near the boundary."""
    g = g[SCHEDULE].copy()
    e = canonical(e[ID_FIELDS + ["date", "espn_id", "source_check"]],
                  alias_table() if names is None else names)
    unmatched_names = e.home_team.isna() | e.away_team.isna()
    d = e.loc[~unmatched_names].copy()
    g["pair"] = pairs(g.team1, g.team2)
    d["pair"] = pairs(d.home_team, d.away_team)
    # Quarantine all duplicates before considering an adjacent-day correction.
    dup_g = g.duplicated(FIXTURE, keep=False)
    dup_d = d.duplicated(FIXTURE, keep=False)
    blocked = pd.concat([g.loc[dup_g, FIXTURE], d.loc[dup_d, FIXTURE]]).drop_duplicates()
    blocked_idx = pd.MultiIndex.from_frame(blocked)
    ambiguous = pd.MultiIndex.from_frame(g[FIXTURE]).isin(blocked_idx)
    left = g.loc[~ambiguous].copy()
    right = d.loc[~pd.MultiIndex.from_frame(d[FIXTURE]).isin(blocked_idx)].copy()
    key = ["season", "date", "pair"]
    exact = left.merge(right, on=key, validate="1:1").assign(offset_days=0)
    remaining = left.loc[~pd.MultiIndex.from_frame(left[KEY]).isin(
        pd.MultiIndex.from_frame(exact[KEY]))]
    candidates = right[~right.game_id.isin(exact.game_id)].copy()
    hrs = candidates.tip_utc.dt.tz_convert(ET).dt.hour
    candidates = candidates[(hrs < 5) | (hrs >= 23)].copy()
    candidates["offset_days"] = hrs.loc[candidates.index].lt(5).astype(int) * 2 - 1
    candidates["date"] -= pd.to_timedelta(candidates.offset_days, unit="D")
    alt = remaining.merge(candidates, on=key)
    alt = alt[~alt.duplicated(KEY, False) & ~alt.game_id.duplicated(False)]
    matched = pd.concat([exact, alt], ignore_index=True)
    if matched.game_id.duplicated().any():
        raise ValueError("CBBD identity reused")
    out = g.merge(matched.drop(columns=["team1", "team2", "date", "neutral", "pair"]),
                  how="left", on=KEY, validate="1:1")
    out["status"] = "no_candidate"
    out.loc[ambiguous, "status"] = "ambiguous"
    out.loc[out.offset_days.eq(0), "status"] = "exact"
    out.loc[out.offset_days.abs().eq(1), "status"] = "midnight_review"
    out["role_conflict"] = out.game_id.notna() & out.neutral.eq(0) & out.home_team.ne(out.team2)
    for col in ["game_id", "home_id", "away_id", "offset_days"]:
        out[col] = out[col].astype("Int64")
    # CBBD labels home/away even when a game is neutral.
    out["canonical_game_id"] = out.season.astype(str) + "/" + out.muid.astype(str)
    orphan = e.loc[~e.game_id.isin(out.game_id)].copy()
    orphan["reason"] = "no_unique_fixture"
    orphan.loc[unmatched_names.reindex(orphan.index), "reason"] = "outside_alias_scope"
    return out, orphan



def supplement(d, path=None):
    """Allow a separately sourced, dual-checked fixture only for a unique unmatched key."""
    links = pd.read_csv(path or Path(__file__).with_name("supplement.csv"), dtype={"espn_id": str})
    d = d.copy()
    for r in links.itertuples(index=False):
        tip = pd.Timestamp(r.tip_utc).tz_convert("UTC")
        date = tip.tz_convert(ET).tz_localize(None).normalize()
        idx = (d.team1.eq(r.away_team) & d.team2.eq(r.home_team) & d.date.eq(date)
               & d.season.eq(r.season) & d.neutral.eq(0))
        if not idx.any():
            continue
        if (idx.sum() != 1 or not d.loc[idx, "status"].eq("no_candidate").all()
                or d.espn_id.eq(r.espn_id).any() or f"/gameId/{r.espn_id}/" not in r.event):
            raise ValueError("Conflicting supplemental identity")
        for name, value in dict(status="espn_schedule", source_check="two_schedules",
                                home_team=r.home_team, away_team=r.away_team, tip_utc=tip,
                                espn_id=r.espn_id, verified_identity=True, offset_days=0).items():
            d.loc[idx, name] = value
    return d
