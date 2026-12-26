"""The four contract tables (schedule, boxes, ratings, history) and the Torvik/ESPN reconciliation behind them."""
import csv
import datetime as dt
import glob
import gzip
import json
import re
from hashlib import sha256

import numpy as np
import pandas as pd

from research_v2.features import rates
from research_v4.pregame.build import BOXES, HISTORY, RATINGS, SCHEDULE, present
from src import build_dataset as B
from .sources import EAST, FWD, OPS, SEASON, et_day, iso, now, play_lines, read_json, write

PLAYS = "ESPN play-by-play"
GAME_TYPES = {"conf", "nonconf", "conf_tourney", "postseason"}
OFF = {"STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_FORFEIT", "STATUS_ABANDONED"}
DAY, MINUTE = pd.Timedelta(days=1), pd.Timedelta(minutes=1)


def ts(x):
    return pd.Timestamp(x).tz_convert("UTC")


def sha(value):
    return sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def plain(row):
    """One table row as comparable text values."""
    return {k: None if v is None or v is pd.NaT or v != v else f"{v:.10g}" if isinstance(v, (int, float, np.number)) else str(v) for k, v in row.items()}


class Receipts:
    """When each row's present content was first in hand here.  Append-only; changed content gets a new receipt."""

    def __init__(self, path=None):
        self.path, self.last, self.new = path or OPS / "receipts.csv", {}, []
        if self.path.exists():
            with self.path.open() as f:
                self.last = {(r["kind"], r["key"]): (r["sha"], r["received_utc"]) for r in csv.DictReader(f)}

    def get(self, kind, key, content, received):
        code = sha(content)[:16]
        old = self.last.get((kind, key))
        if old is None or old[0] != code:
            self.last[kind, key] = old = (code, received)
            self.new.append((kind, key, code, received))
        return old[1]

    def save(self):
        if not self.new:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        first = not self.path.exists()
        with self.path.open("a", newline="") as f:
            w = csv.writer(f)
            if first:
                w.writerow(["kind", "key", "sha", "received_utc"])
            w.writerows(self.new)
        self.new = []


# ----------------------------------------------------------------------------- identity of games
def pair_up(g, e, ids):
    """Torvik rows and ESPN events of the same two teams, at most one day apart.  Anything not one-to-one stays unpaired."""
    e = e.assign(away_team=e.away_id.map(ids), home_team=e.home_id.map(ids))
    a = g[["muid", "date", "team1", "team2"]].assign(pair=["|".join(sorted(p)) for p in zip(g.team1, g.team2)])
    d1 = e.dropna(subset=["away_team", "home_team"])
    b = d1[["id", "date", "status"]].assign(pair=["|".join(sorted(p)) for p in zip(d1.away_team, d1.home_team)])
    b = b[~b.status.isin(OFF)]
    m = a.merge(b, on="pair", suffixes=("", "_espn"))
    m["gap"] = (m.date_espn - m.date).dt.days
    m = m[m.gap.abs() <= 1].sort_values("gap", key=abs)
    exact = m[m.gap == 0]
    exact = exact[~exact.muid.duplicated(False) & ~exact.id.duplicated(False)]
    near = m[(m.gap != 0) & ~m.muid.isin(exact.muid) & ~m.id.isin(exact.id)]
    near = near[~near.muid.duplicated(False) & ~near.id.duplicated(False)]
    return pd.concat([exact, near]), e


# ----------------------------------------------------------------------------- boxes
def final_clock(summary, date, received, tip):
    """(final_utc, source).  The last play's wall clock when it is believable, otherwise the latest moment the game can have ended."""
    s, days = summary or {}, lambda t: (pd.Timestamp(et_day(t)) - date).days
    if s.get("last_wallclock"):
        first, last = ts(s["first_wallclock"]) - tip, ts(s["last_wallclock"]) - tip
        if -30 * MINUTE <= first <= 180 * MINUTE and 60 * MINUTE <= last <= 360 * MINUTE and tip + last <= received and 0 <= days(tip + last) <= 1:
            return iso(tip + last), "espn_last_play_wallclock"
    if 0 <= days(received) <= 1:
        return iso(received), "first_seen_final_here"
    return iso(pd.Timestamp(date + 2 * DAY).tz_localize(EAST) - pd.Timedelta(seconds=1)), "bound_end_of_next_day"


def shooting_adds_up(r, i):
    return r[f"t{i}_pts"] == 2 * r[f"t{i}_fgm"] + r[f"t{i}_tpm"] + r[f"t{i}_ftm"]


def from_plays(r, ids_of, lines):
    """{column: corrected value} for a box whose made shots fall one two-pointer short of its own score, else None.
    Used only when the play-by-play adds up exactly to the final score of BOTH teams and agrees with every other shot in the box.
    (Typically a basket credited to the team and no shooter.)  V3's training left such boxes out of the team rates instead."""
    fix = {}
    for i in (1, 2):
        p = lines.get(ids_of[i])
        if p is None or p["pts"] != r[f"t{i}_pts"] or p["pts"] != 2 * p["fgm"] + p["tpm"] + p["ftm"]:
            return None
        if any(p[k] != r[f"t{i}_{k}"] for k in ("tpm", "tpa", "ftm", "fta")):
            return None
        extra = p["fgm"] - r[f"t{i}_fgm"]
        if extra != p["fga"] - r[f"t{i}_fga"] or extra not in (0, 1) or (extra == 0) != shooting_adds_up(r, i):
            return None
        if extra:
            fix.update({f"t{i}_fgm": float(p["fgm"]), f"t{i}_fga": float(p["fga"])})
    return fix or None


def boxes(g, sked_received, e, summary, ids, receipts, plays=play_lines, correct=True):
    """(contract box rows of every D1 final, sidecar rows, reconciliation report)."""
    final = g[(g.played == 1) & g.t1_pts.notna()]
    m, e = pair_up(final, e, ids)
    ev = e.set_index("id")
    d1 = e[e.away_team.notna() & e.home_team.notna()]
    done = d1[d1.completed & ~d1.status.isin(OFF)]
    link = m[m.id.isin(done.id)].set_index("muid").id
    rows, side = [], []
    report = dict(torvik_finals=len(final), espn_finals=len(done), missing_in_torvik=[], missing_in_espn=[], score_conflicts=[], incoherent=[], corrected=[],
                  overtime_conflicts=[], pending=[])
    label = lambda d, a, h: f"{pd.Timestamp(d).date()} {a} at {h}"
    for r in done[~done.id.isin(link)].itertuples():
        report["missing_in_torvik"].append(dict(date=str(r.date.date()), game=label(r.date, r.away_team, r.home_team), espn_id=r.id))
    today = pd.Timestamp(et_day(now()))
    for r in d1[(d1.date < today) & ~d1.completed & ~d1.status.isin(OFF)].itertuples():
        report["pending"].append(dict(date=str(r.date.date()), game=label(r.date, r.away_team, r.home_team), espn_id=r.id, status=r.status))
    ok = rates(final.reset_index(drop=True))[3].to_numpy() if len(final) else []
    for r, good in zip(final.to_dict("records"), ok):
        name = label(r["date"], r["team1"], r["team2"])
        i = link.get(r["muid"])
        if i is None:
            report["missing_in_espn"].append(dict(date=str(r["date"].date()), game=name, muid=r["muid"]))
            continue
        x, s = ev.loc[i], summary.get(i)
        flip = x.away_team != r["team1"]
        if (float(x.home_score if flip else x.away_score), float(x.away_score if flip else x.home_score)) != (r["t1_pts"], r["t2_pts"]):
            report["score_conflicts"].append(dict(date=str(r["date"].date()), game=name, espn_id=i))
        if x.period - 2 != r["overtimes"]:
            report["overtime_conflicts"].append(dict(date=str(r["date"].date()), game=name, espn_id=i))
        received = max(ts(t) for t in (sked_received, x.seen_utc, *([s["received_utc"]] if s else [])))
        box_source = "torvik"
        if not good:
            espn_id = {1: x.home_id if flip else x.away_id, 2: x.away_id if flip else x.home_id}
            try:
                lines, at = plays(i) if correct else ({}, None)
            except (RuntimeError, ValueError):                      # no play-by-play now: the box stays unresolved and blocks
                lines, at = {}, None
            fix = from_plays(r, espn_id, lines)
            report["incoherent"].append(dict(date=str(r["date"].date()), game=name, espn_id=i, resolved=bool(fix)))
            if fix:
                report["corrected"] += [dict(game_id=i, date=str(r["date"].date()), team1=r["team1"], team2=r["team2"], field=k, old=r[k], new=v, source=PLAYS,
                                             source_received_utc=at) for k, v in fix.items()]
                r.update(fix)
                received, box_source = max(received, ts(at)), "torvik, FGM and FGA of one team from " + PLAYS
        halves = [h if isinstance(h, list) else [] for h in (x.home_halves, x.away_halves)]
        full = all(len(h) >= 2 and h[0] is not None and h[1] is not None for h in halves)
        row = {k: r[k] for k in BOXES if k in r}
        row.update(venue_city=x.venue_city, venue_state=x.venue_state, h1_total=halves[0][0] + halves[1][0] if full else np.nan,
                   h2_total=halves[0][1] + halves[1][1] if full else np.nan)
        first = receipts.get("box", r["muid"], plain(dict(row, clock=s and s["last_wallclock"])), iso(received))
        final_utc, clock = final_clock(s, r["date"], ts(first), x.tip)
        rows.append(dict(row, final_utc=final_utc, received_utc=first))
        side.append(dict(muid=r["muid"], date=str(r["date"].date()), espn_id=i, final_utc=final_utc, final_source=clock, box_source=box_source, received_utc=first))
    b = pd.DataFrame(rows, columns=BOXES).sort_values(["date", "muid"]).reset_index(drop=True)
    return b, pd.DataFrame(side), dict(report, espn_final_dates=done_dates(done, link, final))


def log_corrections(corrections, path=None):
    """Append each correction once, with the time it was first recorded."""
    path = path or OPS / "box_corrections.jsonl"
    key = lambda c: (c["game_id"], c["field"], c["old"], c["new"])
    have = {key(json.loads(x)) for x in path.read_text().splitlines()} if path.exists() else set()
    new = [c for c in corrections if key(c) not in have]
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.writelines(json.dumps(dict(c, found_utc=iso(now()))) + "\n" for c in new)
    return len(new)


def done_dates(done, link, final):
    """ESPN's independent list of D1 finals by league date (Torvik's date where the two are linked, else the Eastern day)."""
    league = dict(zip(link.values, final.set_index("muid").date.reindex(link.index)))
    return pd.Series([league.get(i, d) for i, d in zip(done.id, done.date)], dtype="datetime64[ns]")


def coverage(report, cutoff):
    """(ESPN's count of D1 finals through the cutoff day, reasons the day is not complete)."""
    day = str(pd.Timestamp(cutoff).date())
    bad = [f"{k}: {x['game']}" for k in ("missing_in_torvik", "missing_in_espn", "score_conflicts", "pending") for x in report[k] if x["date"] <= day]
    bad += [f"box does not add up: {x['game']}" for x in report["incoherent"] if x["date"] <= day and not x["resolved"]]
    return int((report["espn_final_dates"] <= pd.Timestamp(cutoff)).sum()), bad


# ----------------------------------------------------------------------------- schedule
def schedule(g, sked_received, e, ids, receipts, first, last):
    """Every known D1 game from first to last Eastern day.  -> frame with the contract columns plus detail, muid and ESPN names.
    A field that is unknown or disputed is left empty, so the contract itself abstains; `detail` says why."""
    lo, hi = pd.Timestamp(first), pd.Timestamp(last)
    g = g[g.date.between(lo - DAY, hi + DAY)]
    m, e = pair_up(g, e, ids)
    e = e[e.date.between(lo - DAY, hi + DAY)]
    link = m.set_index("id").muid
    torvik = g.set_index("muid")
    out = []
    for x in e.itertuples():
        d1 = isinstance(x.away_team, str), isinstance(x.home_team, str)
        tbd = [unknown(i, n) and not k for k, i, n in zip(d1, (x.away_id, x.home_id), (x.away_name, x.home_name))]
        if not all(a or b for a, b in zip(d1, tbd)):
            continue                                                # a team outside Division I
        t = torvik.loc[link[x.id]] if x.id in link.index else None
        why = []
        row = dict(game_id=x.id, season=SEASON, date=x.date, tip_utc=iso(x.tip), team1=x.away_team if d1[0] else None, team2=x.home_team if d1[1] else None,
                   neutral=x.neutral, venue_city=x.venue_city, venue_state=x.venue_state, game_type=None)
        if x.status in OFF:
            why.append("not being played: " + x.status.removeprefix("STATUS_").lower())
        if any(tbd):
            why.append("opponent not known yet")
        if not x.time_valid:                                        # ESPN's own flag.  Late hours are real: it lists midnight tips as 11:59 PM
            row["tip_utc"] = None
            why.append("tip time not set")
        tip_known = row["tip_utc"]
        if not (present(x.venue_city) and present(x.venue_state)):
            why.append("venue not known")
        if t is None:
            if x.status not in OFF and not any(tbd):
                why.append("not in Torvik's schedule")
        else:
            row.update(team1=t.team1, team2=t.team2, neutral=int(t.neutral), game_type=t.game_type if t.game_type in GAME_TYPES else None)
            if row["game_type"] is None:
                why.append("game type not known")
            if t.date != x.date:
                row["tip_utc"] = None
                why.append(f"date conflict: Torvik {t.date.date()}, ESPN {x.date.date()}")
            if t.team1 != x.away_team and not t.neutral and not x.neutral:
                row["neutral"] = None
                why.append("home team conflict between Torvik and ESPN")
        received = max(ts(x.seen_utc), ts(sked_received)) if t is not None else ts(x.seen_utc)
        out.append(dict(row, muid=None if t is None else t.name, away_name=x.away_name, home_name=x.home_name, espn_neutral=x.neutral, status=x.status,
                        detail="; ".join(why), scheduled=x.status not in OFF, seen=received, tip_known=tip_known))
    for t in g[~g.muid.isin(m.muid)].itertuples():
        if not (t.played == 1 and t.t1_pts == t.t1_pts):
            out.append(dict(game_id="torvik:" + t.muid, season=SEASON, date=t.date, tip_utc=None, team1=t.team1, team2=t.team2, neutral=int(t.neutral), venue_city=None,
                            venue_state=None, game_type=t.game_type, muid=t.muid, away_name=None, home_name=None, espn_neutral=None, status=None,
                            detail="no ESPN event", scheduled=True, seen=ts(sked_received), tip_known=None))
    s = pd.DataFrame(out, columns=[*(c for c in SCHEDULE if c != "received_utc"), "muid", "away_name", "home_name", "espn_neutral", "status", "detail", "scheduled", "seen", "tip_known"])
    s = s[s.date.between(lo, hi)].sort_values(["date", "game_id"]).reset_index(drop=True)
    s["neutral"], s["scheduled"] = pd.to_numeric(s.neutral), s.scheduled.astype(bool)      # also when no game is listed at all
    for day, d in s[s.scheduled].groupby("date"):                    # one doubtful listing must not take the whole slate down
        both = pd.concat([d.team1, d.team2]).dropna()
        twice = set(both[both.duplicated(False)])
        hit = d.index[d.team1.isin(twice) | d.team2.isin(twice)]
        s.loc[hit, ["team1", "team2"]] = None
        s.loc[hit, "detail"] = [f"{x}; team listed twice that day".strip("; ") for x in s.loc[hit, "detail"]]
    fields = [c for c in SCHEDULE if c != "received_utc"]
    s["received_utc"] = [receipts.get("game", r["game_id"], plain({k: r[k] for k in fields}), iso(r["seen"])) for r in s.to_dict("records")]
    return s.drop(columns="seen")


def unknown(i, name):
    """ESPN's placeholder for a team that is not known yet."""
    return str(i).startswith("-") or str(name).strip().upper().startswith("TBD") or not present(str(name))


# ----------------------------------------------------------------------------- ratings
def rating_clock_ok(at):
    """A UTC-dated copy must be taken on that Eastern day, at or after 5 a.m. ET."""
    utc = ts(at)
    local = utc.tz_convert(EAST)
    return utc.date() == local.date() and local.hour >= 5


def rating_copies(folders=None, *, excluded=None):
    """{effective day: (path, receipt)} of clean daily copies.  A copy saved on day D before the first tip is filed as D-1, exactly as
    forward_log does.  Receipt: the later of the name's stamp and the write time inside the gzip header, never the file system's.
    This package's own copy comes first, so a data/forward copy that arrives later by git cannot change a vintage already in use."""
    out = {}
    for folder in folders or (OPS / "ratings", FWD / "ratings_current"):
        for p in sorted(glob.glob(f"{folder}/*.json.gz")):
            m = re.match(r"(\d{8})T(\d{2})(\d{2})Z(\.pretip)?\.json", p.rsplit("/", 1)[1])
            if not m or not (int(m[2]) < 16 or m[4]):
                continue
            named = pd.Timestamp(f"{m[1]}T{m[2]}{m[3]}Z")
            # Ignore early copies in place. Never relabel them or let one claim a later morning.
            if not rating_clock_ok(named):
                if excluded is not None:
                    excluded.append(p.rsplit("/", 1)[1])
                continue
            with gzip.open(p) as z:
                z.read(1)
                wrote = pd.Timestamp(z.mtime or 0, unit="s", tz="UTC")
            receipt = wrote if named <= wrote < named + pd.Timedelta(minutes=30) else named + pd.Timedelta(minutes=5)
            if et_day(receipt) != named.date():
                if excluded is not None:
                    excluded.append(p.rsplit("/", 1)[1])
                continue
            day = pd.Timestamp(m[1]) - DAY
            out.setdefault(day, (p, receipt))
    return dict(sorted(out.items()))


def rating_rows(path, day, receipt):
    js = json.load(gzip.open(path))
    r = pd.DataFrame([(SEASON, B.TM_ALIAS.get(x[1], x[1]), day, float(x[4]), float(x[6]), float(x[44]), iso(receipt)) for x in js], columns=RATINGS)
    if len(r) < 300 or r.team.duplicated().any():
        raise ValueError(f"ratings copy {path}: {len(r)} teams")
    return r


def ratings(oldest_cutoff, copies=None):
    """Every held vintage from the newest one at or before `oldest_cutoff` on.  (Older ones can never be used.)"""
    copies = rating_copies() if copies is None else copies
    days = [d for d in copies if d <= pd.Timestamp(oldest_cutoff)][-1:] + [d for d in copies if d > pd.Timestamp(oldest_cutoff)]
    if not days:
        return pd.DataFrame(columns=RATINGS)
    return pd.concat([rating_rows(copies[d][0], d, copies[d][1]) for d in days], ignore_index=True)


def missing_days(copies, today):
    """Mornings before today on which no clean copy was saved (each is the vintage effective the day before).  Never filled in later."""
    if not copies:
        return []
    return [str((d + DAY).date()) for d in pd.date_range(min(copies), pd.Timestamp(today) - 2 * DAY) if d not in copies]


# ----------------------------------------------------------------------------- history
def history(put):
    """The pinned 2016-2026 package.  Built once; its receipt is the first time this host held the finished file."""
    note = OPS / "store/history.json"
    h = read_json(note)
    if h and (OPS / f"store/{h['sha256']}.parquet").exists():
        return h
    from research_v3.openers import data
    g = data.raw()
    code, rows = put(g[g.season.lt(SEASON)][HISTORY])
    if not h or h["sha256"] != code:
        h = dict(sha256=code, rows=rows, received_utc=iso(now()), source="data/processed/games.parquet + p2_games.parquet, seasons 2016-2026")
        write(note, json.dumps(h, indent=1))
    return h

