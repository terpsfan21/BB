"""Downloads and private paths.  Torvik (schedule, boxes, ratings) and ESPN (tips, venues, halves, final clocks).

A receipt here is always this host's clock read after the body arrived.  No timestamp is ever inferred from a file date."""
import datetime as dt
import gzip
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from src import build_dataset as B
from src import fetch_espn_v2 as E2
from .lookup import EAST, OPS, ROOT

RAW = OPS / "raw"
FWD = ROOT / "data/forward"
SEASON = 2027
FIRST = dt.date(SEASON - 1, 11, 1)
UTC = dt.timezone.utc
PARALLEL = 8
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={i}"
SKED = f"https://barttorvik.com/{SEASON}_super_sked.csv"


def now():
    return dt.datetime.now(UTC)


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def et_day(t):
    return pd.Timestamp(t).tz_convert(EAST).date()


def http(url, headers=None, tries=4):
    """(status, body, lower-case response headers, receipt)."""
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip", **(headers or {})})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return r.status, body, {a.lower(): b for a, b in r.headers.items()}, now()
        except urllib.error.HTTPError as e:
            if e.code in (304, 404, 410):
                return e.code, b"", {}, now()
        except (OSError, EOFError):
            pass
        time.sleep(1.5 ** k)
    raise RuntimeError(f"download failed: {url}")


def write(path, data):
    """Replace a file in one step."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part{os.getpid()}")
    part.write_bytes(data if isinstance(data, bytes) else data.encode())
    os.replace(part, path)


def read_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def pack(value):
    return gzip.compress(json.dumps(value).encode(), mtime=0)


# ----------------------------------------------------------------------------- Torvik
def torvik_schedule(refresh=True):
    """(every D1 row of the season in the training layout, receipt of the content in use, when it was last confirmed to be current)."""
    path, meta = RAW / f"torvik/sked/{SEASON}.csv", RAW / f"torvik/sked/{SEASON}.json"
    m = read_json(meta, {})
    if refresh or not path.exists():
        known = path.exists() and m.get("received_utc")
        status, body, head, at = http(SKED, {"If-None-Match": m["etag"]} if known and m.get("etag") else None)
        if status == 200 and len(body) > 1_000_000 and body.lstrip()[:1] != b"<":
            if not known or path.read_bytes() != body:
                write(path, body)
                m = {"received_utc": iso(at)}
            m.update(etag=head.get("etag"), last_modified=head.get("last-modified"))
        elif status != 304:
            raise RuntimeError(f"Torvik schedule: status {status}, {len(body)} bytes")
        m["checked_utc"] = iso(at)
        write(meta, json.dumps(m))
    B.RAW = str(RAW)
    g = B.load_sked(SEASON, played_only=False)
    return g[g.game_type != "non_d1"].reset_index(drop=True), m["received_utc"], m["checked_utc"]


# ----------------------------------------------------------------------------- ESPN
def slim(ev):
    """The scoreboard fields used here."""
    c = ev["competitions"][0]
    v, s = c.get("venue") or {}, c["status"]
    where = v.get("address") or {}
    row = dict(id=str(ev["id"]), date_utc=ev["date"], time_valid=bool(c.get("timeValid", True)), status=s["type"].get("name"),
               completed=bool(s["type"].get("completed")), period=s.get("period"), neutral=int(bool(c.get("neutralSite"))),
               conf_game=c.get("conferenceCompetition"), venue=v.get("fullName"), venue_city=where.get("city"), venue_state=where.get("state"),
               note="; ".join(n.get("headline", "") for n in c.get("notes", []) if n.get("headline")))
    for t in c["competitors"]:
        p, team = t["homeAway"], t["team"]
        row.update({p + "_id": str(team.get("id")), p: team.get("location"), p + "_name": team.get("displayName"), p + "_short": team.get("shortDisplayName"),
                    p + "_score": t.get("score"), p + "_halves": [l.get("value") for l in t.get("linescores", [])]})
    return row


def slim_summary(js):
    """Play clocks and team totals of one game."""
    clocks = sorted(p["wallclock"] for p in js.get("plays") or [] if p.get("wallclock"))
    comp = ((js.get("header") or {}).get("competitions") or [{}])[0]
    return dict(completed=bool(((comp.get("status") or {}).get("type") or {}).get("completed")), last_wallclock=clocks[-1] if clocks else None,
                first_wallclock=clocks[0] if clocks else None, plays=len(js.get("plays") or []), wallclocks=len(clocks),
                box={str(t["team"]["id"]): {s.get("name"): s.get("displayValue") for s in t.get("statistics", [])}
                     for t in (js.get("boxscore") or {}).get("teams", [])})


def espn_day(day, refresh):
    """{"received_utc", "checked_utc", "events"} for one listing date.  received_utc is when this exact content first arrived."""
    path = RAW / f"espn/scoreboard/{day}.json.gz"
    old = read_json(path)
    if old and not refresh:
        return old
    status, body, _, at = http(E2.SB.format(d=day.strftime("%Y%m%d")))
    js = json.loads(body) if status == 200 else {}
    if not isinstance(js.get("events"), list) or len(js["events"]) >= 500:
        raise RuntimeError(f"ESPN scoreboard {day}: status {status} or cut off")
    events = [slim(e) for e in js["events"]]
    out = dict(received_utc=old["received_utc"] if old and old["events"] == events else iso(at), checked_utc=iso(at), events=events)
    write(path, pack(out))
    return out


def espn_schedule(today, ahead=6, back=3, refresh=True):
    """Every event of the season through today + ahead.  A date is left alone once it was read more than `back` days after it.
    attrs["checked"]: when each listing date was last read."""
    days = [FIRST + dt.timedelta(k) for k in range((today - FIRST).days + ahead + 1)]

    def one(day):
        old = read_json(RAW / f"espn/scoreboard/{day}.json.gz")
        settled = old and et_day(old["checked_utc"]) > day + dt.timedelta(back)
        return espn_day(day, refresh=refresh and not settled)

    with ThreadPoolExecutor(PARALLEL) as ex:
        got = list(ex.map(one, days))
    e = pd.DataFrame([dict(x, seen_utc=d["received_utc"]) for d in got for x in d["events"]]).drop_duplicates("id", keep="last").reset_index(drop=True)
    e["tip"] = pd.to_datetime(e.date_utc, utc=True)
    e["date"] = e.tip.dt.tz_convert(EAST).dt.tz_localize(None).dt.normalize()
    e.attrs["checked"] = {str(day): d["checked_utc"] for day, d in zip(days, got)}
    return e


def summaries(finals, today, back=3, refresh=True):
    """({event id: slim summary}, calls made, calls failed).  A finished game is read once, then once a day for `back` days."""
    folder = RAW / "espn/summary"
    cache = {p.name[:10]: read_json(p) for p in folder.glob("*.json.gz")}
    have = {i: s for d in cache.values() for i, s in d.items()}

    def wanted(e):
        s = have.get(e.id)
        return s is None or not s["completed"] or (e.date.date() >= today - dt.timedelta(back) and et_day(s["checked_utc"]) < today)

    def one(e):
        try:
            status, body, _, at = http(SUMMARY.format(i=e.id))
            return e, dict(slim_summary(json.loads(body)), received_utc=iso(at), checked_utc=iso(at)) if status == 200 else None
        except (RuntimeError, ValueError, KeyError):
            return e, None                                          # tried again at the next run

    clock = {"received_utc", "checked_utc"}
    todo = [e for e in finals.itertuples() if wanted(e)] if refresh else []
    bad = 0
    with ThreadPoolExecutor(PARALLEL) as ex:
        for e, s in ex.map(one, todo):
            if s is None:
                bad += 1
                continue
            old = have.get(e.id)
            if old and all(old.get(k) == v for k, v in s.items() if k not in clock):
                s["received_utc"] = old["received_utc"]             # same content: it was already in hand then
            have[e.id] = cache.setdefault(str(e.date.date()), {})[e.id] = s
    for day in {str(e.date.date()) for e in todo} & set(cache):
        write(folder / f"{day}.json.gz", pack(cache[day]))
    return have, len(todo), bad


def play_lines(event):
    """{team id: shooting line counted from ESPN's play-by-play}, receipt.  Read only when a box does not add up to the score."""
    path = RAW / f"espn/plays/{event}.json.gz"
    got = read_json(path)
    if got is None:
        status, body, _, at = http(SUMMARY.format(i=event))
        plays = json.loads(body).get("plays") or [] if status == 200 else []
        got = dict(received_utc=iso(at), plays=[dict(team=str((p.get("team") or {}).get("id")), worth=p.get("pointsAttempted"), made=p.get("scoringPlay"),
                                                     value=p.get("scoreValue"), text=p.get("text"), clock=(p.get("clock") or {}).get("displayValue"),
                                                     half=(p.get("period") or {}).get("number")) for p in plays if p.get("pointsAttempted")])
        if got["plays"]:
            write(path, pack(got))
    lines = {}
    for p in got["plays"]:
        t = lines.setdefault(p["team"], dict(fgm=0, fga=0, tpm=0, tpa=0, ftm=0, fta=0, pts=0))
        for made, tried in {1: [("ftm", "fta")], 2: [("fgm", "fga")], 3: [("fgm", "fga"), ("tpm", "tpa")]}[p["worth"]]:
            t[tried] += 1
            t[made] += bool(p["made"])
        t["pts"] += p["value"] if p["made"] else 0
    return lines, got["received_utc"]


def team_ids():
    """ESPN team id -> Torvik name, the canonical spelling."""
    from src.rebuild_inputs import NEW_TO_D1
    m = pd.read_csv(ROOT / "data/processed/team_map.csv", dtype=str)
    return {**dict(zip(m.espn_team_id, m.team)), **NEW_TO_D1}
