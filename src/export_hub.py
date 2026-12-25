"""Build the data bundle for the CBB Hub page, and log PropLine odds snapshots.

  python3 src/export_hub.py              # pull odds once, then write the bundle
  python3 src/export_hub.py --no-fetch   # rebuild the bundle from what is already on disk
  python3 src/export_hub.py --days 3     # how many days of slate after today (default 3)

What it does
  1. One PropLine request for the college basketball slate (full-game spreads, totals and moneylines at FanDuel,
     DraftKings, BetMGM and Pinnacle).  Every quote seen is appended to
     data/raw/propline/quotes.csv with the time of the pull, so history builds up one snapshot
     per run.  The free tier allows 1,000 requests a day; this uses one per run.
  2. Writes data/raw/hub_export/cbb_hub_latest.json (the file the page imports), a
     timestamped copy beside it, and quotes_latest.csv / slate_latest.csv for a spreadsheet.

The API key is read from the PROPLINE_API_KEY environment variable and sent in a request header.
It is never written to any file.  (In the Claude cloud environment the variable is not set and the
network proxy adds the key instead.)

Everything under data/raw is ignored by git: PropLine's terms allow local storage for research
but not republishing the data in bulk, and this repository is public.

Labels that matter
  * PropLine's free tier supplies no opening line, so the earliest quote this log holds for a
    game is called "first observed", never "open".
  * The frozen v1 signal is copied from data/forward/predictions.csv unchanged, with its kind
    (prospective or reconstruction).  Nothing here recomputes or alters the model.
  * Team efficiency in the venue splits comes from Torvik's team-slice feed (games played only,
    no preseason prior), so it differs from the headline T-Rank numbers.
"""
import csv
import datetime as dt
import glob
import gzip
import io
import json
import os
from pathlib import Path
import sys
import urllib.request

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from integrity import hub as audit_hub, quotes as IQ  # noqa: E402
from model_margin_watch import build_margin_watch  # noqa: E402
from daily_parlay import daily_parlay  # noqa: E402
from player_availability import attach_team_reports, read_snapshot  # noqa: E402
from track_record import log_my_projections, log_parlay, parlay_record, v1_leans, ev_record, fd_ev_flags, log_ev_flags  # noqa: E402
import spread_forward  # noqa: E402
from player_impact import build_player_impact, load_player_data, log_scenarios  # noqa: E402
from team_ratings import GAME_COLUMNS, HISTORY, make_snapshot, project_game  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
FWD = os.path.join(ROOT, "data", "forward")
PL_DIR = os.path.join(ROOT, "data", "raw", "propline")
QUOTES = os.path.join(PL_DIR, "quotes.csv")
OUT = os.path.join(ROOT, "data", "raw", "hub_export")
SHOOTYHOOPS = os.path.join(ROOT, "data", "raw", "shootyhoops", "rankings.json")
SEASON = 2027
UA = {"User-Agent": "Mozilla/5.0"}
BOOKS = {"fanduel": "FanDuel", "draftkings": "DraftKings", "betmgm": "BetMGM", "pinnacle": "Pinnacle"}
PL_URL = "https://api.prop-line.com/v1/sports/basketball_ncaab/odds?markets=spreads,totals,h2h&bookmakers=" + ",".join(BOOKS)
QCOLS = ["obs_ts_utc", "pl_event", "away", "home", "commence_utc", "book", "market", "point", "price1", "price2", "book_ts_utc"]
# Torvik team-slice columns (checked against the labelled 2027_fffinal.csv): value index, and whether higher is better
STATS = [("efg", 7, 1), ("to", 11, -1), ("or", 13, 1), ("ftr", 9, 1), ("p2", 16, 1), ("p3", 18, 1), ("r3", 24, 0), ("ft", 35, 1),
         ("efgd", 8, -1), ("tod", 12, 1), ("ord", 14, -1), ("ftrd", 10, -1), ("p2d", 17, -1), ("p3d", 19, -1), ("r3d", 25, 0)]


def utc_now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http(url, headers=None, timeout=120):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers or UA), timeout=timeout).read()


# ----------------------------------------------------------------------------- PropLine snapshot
def fetch_propline(quote_directory=None, *, audit=None):
    """Append one pregame quote snapshot and return the row count and quota headers."""
    h = {"User-Agent": "cbb-hub-export", "Accept": "application/json", "X-API-Key": os.environ.get("PROPLINE_API_KEY", "proxy-injected")}
    if audit is not None:
        audit.requesting(45)
    with urllib.request.urlopen(urllib.request.Request(PL_URL, headers=h), timeout=45) as r:
        quota = r.headers
        events = json.load(r) if audit is None else audit.decode(r)
    now = utc_now()
    rows, odd = [], []                     # odd: quotes that never reach the archive, kept so they can be audited
    for e in events:
        ak, hk = e.get("away_team_key"), e.get("home_team_key")
        if e.get("live") or e["commence_time"] <= now or not ak or not hk or ak == hk:
            continue                       # in play, started, or a duplicate/mislabelled listing
        for b in e.get("bookmakers", []):
            for m in b.get("markets", []):
                if b["key"] in BOOKS and m.get("suspended_at") and m.get("line_type") == "main" and not m.get("team") and not m.get("period"):
                    odd.append([now, e["id"], ak, hk, BOOKS[b["key"]], m.get("key"), "SUSPENDED", m.get("suspended_at"), "", ""])
                if b["key"] not in BOOKS or m.get("line_type") != "main" or m.get("team") or m.get("period") or m.get("suspended_at"):
                    continue
                o = m.get("outcomes", [])
                base = [now, e["id"], ak.replace("_", " "), hk.replace("_", " "), e["commence_time"], BOOKS[b["key"]]]
                if m["key"] == "totals":
                    d = {x["name"]: x for x in o}
                    if "Over" in d and "Under" in d and d["Over"].get("point") is not None:
                        rows.append(base + ["total", d["Over"]["point"], d["Over"].get("price"), d["Under"].get("price"), m.get("last_update")])
                elif m["key"] in {"spreads", "h2h"}:
                    hm = [x for x in o if x.get("side") == "home" or x.get("name") == e.get("home_team")]
                    aw = [x for x in o if x.get("side") == "away" or x.get("name") == e.get("away_team")]
                    if len(hm) == len(aw) == 1:
                        spread = m["key"] == "spreads"
                        point = hm[0].get("point") if spread else 0
                        if spread and point is not None and aw[0].get("point") is not None and aw[0]["point"] != -point:
                            odd.append([now, e["id"], ak, hk, BOOKS[b["key"]], m["key"], "OPPOSING_SPREADS_DISAGREE", m.get("last_update"), point, aw[0]["point"]])
                        if point is not None:
                            kind = "spread" if spread else "moneyline"
                            rows.append(base + [kind, point, hm[0].get("price"), aw[0].get("price"), m.get("last_update")])
    os.makedirs(PL_DIR, exist_ok=True)
    if quote_directory is None:
        path, writer = Path(QUOTES), open
    else:
        quote_directory.mkdir(parents=True, exist_ok=True)
        path, writer = quote_directory / f"{now[:10]}.csv.gz", gzip.open
    new = not path.exists()
    with writer(path, "at", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(QCOLS)
        w.writerows(rows)
    if odd:
        side = Path(PL_DIR) / "odd_quotes" / f"{now[:10]}.csv"
        side.parent.mkdir(parents=True, exist_ok=True)
        first = not side.exists()
        with side.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if first:
                w.writerow(["obs_ts_utc", "pl_event", "away", "home", "book", "market", "reason", "book_ts_utc", "home_point", "away_point"])
            w.writerows(odd)
    with open(os.path.join(PL_DIR, "quote_polls.txt"), "a") as f:
        f.write(now + "\n")
    return len(rows), quota


# ----------------------------------------------------------------------------- Torvik
def torvik_teams():
    """Headline T-Rank numbers from the newest saved copy, plus the team-slice splits."""
    cur = sorted(glob.glob(f"{FWD}/ratings_current/*.json.gz"))
    tr = None
    if cur and os.path.basename(cur[-1])[:8] != utc_now()[:10].replace("-", ""):
        try:                                               # no copy from today: show the live table (display only, never a model input)
            tr = json.loads(http(f"https://barttorvik.com/{SEASON}_team_results.json"))
            tr, tr_ts = (tr, utc_now()) if len(tr) > 300 and len(tr[0]) >= 45 else (None, None)
        except Exception as error:
            print("live Torvik table skipped, using the newest saved copy:", str(error)[:80])
            tr = None
    if tr:
        pass
    elif cur:
        tr, stamp = json.load(gzip.open(cur[-1])), os.path.basename(cur[-1])[:14]
        tr_ts = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:00Z"
    else:
        tr, tr_ts = json.loads(http(f"https://barttorvik.com/{SEASON}_team_results.json")), utc_now()
    teams = {}
    for x in tr:
        teams[x[1]] = {"rk": x[0], "conf": x[2], "rec": x[3], "oe": round(x[4], 1), "oer": x[5], "de": round(x[6], 1), "der": x[7],
                       "bar": round(x[8], 4), "wab": round(x[41], 2), "wabr": x[42], "t": round(x[44], 1), "sp": {}}
    order = sorted(teams, key=lambda k: -teams[k]["t"])
    for i, k in enumerate(order):
        teams[k]["tr"] = i + 1
    split_ts = utc_now()
    for key, q in (("all", ""), ("H", "&venue=H"), ("A", "&venue=A"), ("N", "&venue=N")):
        try:
            sl = json.loads(http(f"https://barttorvik.com/teamslicejson.php?year={SEASON}&json=1&type=R{q}", timeout=60))
        except Exception as e:
            print(f"torvik split {key} skipped:", str(e)[:80])
            continue
        if not sl or not isinstance(sl[0], list) or len(sl[0]) < 37:
            print(f"torvik split {key} skipped: unexpected format")
            continue
        vals = {s: np.array([float(r[i]) if r[i] not in ("", None) else np.nan for r in sl]) for s, i, _ in STATS}
        vals["oe"] = np.array([float(r[1]) for r in sl])
        vals["de"] = np.array([float(r[2]) for r in sl])
        rank = {}
        for s, _, hi in STATS + [("oe", 1, 1), ("de", 2, -1)]:
            v = pd.Series(vals[s])
            rank[s] = v.rank(ascending=(hi < 0), method="min") if hi else v.rank(ascending=False, method="min")
        for j, r in enumerate(sl):
            if r[0] in teams:
                teams[r[0]]["sp"][key] = {"g": int(r[6]), "rec": str(r[4]).replace("–", "-"), "n": len(sl),
                                          "v": {s: (None if np.isnan(vals[s][j]) else round(float(vals[s][j]), 1)) for s in vals},
                                          "r": {s: (None if np.isnan(rank[s][j]) else int(rank[s][j])) for s in rank}}
    return teams, tr_ts, split_ts


def load_sked():
    d = pd.read_csv(f"{ROOT}/data/raw/torvik/sked/{SEASON}.csv", header=None, low_memory=False)
    g = pd.DataFrame({"muid": d[0], "date": pd.to_datetime(d[1], format="%m/%d/%y").dt.strftime("%Y-%m-%d"), "confs": d[2], "tline": d[4],
                      "gtype": d[6], "neutral": d[7].astype(int), "away": d[8], "home": d[14], "away_wp": d[12], "home_wp": d[18],
                      "away_proj": d[13], "home_proj": d[19], "tempo": d[20], "played": d[23], "away_pts": d[27], "home_pts": d[28],
                      "away_rk": d[46], "home_rk": d[47], "poss_40": d[25], "poss": d[26]})
    return g


def espn_venues(days):
    out = {}
    for day in days:
        try:
            j = json.loads(http("https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
                                f"?dates={day.replace('-', '')}&groups=50&limit=400", timeout=40))
        except Exception as e:
            print("espn venues skipped for", day, str(e)[:60])
            continue
        for e in j.get("events", []):
            c = e["competitions"][0]
            v = c.get("venue") or {}
            a = v.get("address") or {}
            out[str(e["id"])] = {"venue": v.get("fullName"), "city": ", ".join(x for x in (a.get("city"), a.get("state")) if x),
                                 "tip_utc": e.get("date"), "neutral_espn": bool(c.get("neutralSite")),
                                 "espn_teams": [entry.get("team", {}) for entry in c.get("competitors", [])]}
    return out


# ----------------------------------------------------------------------------- quotes
def runs(df, keys):
    """Collapse repeated identical observations into runs: first and last time each value was seen."""
    out = []
    df = df.sort_values("ts")
    for k, g in df.groupby(keys, sort=False):
        prev = None
        for r in g.itertuples():
            sig = (r.pt, r.p1, r.p2)
            if prev is not None and prev["sig"] == sig:
                prev["last"] = r.ts
            else:
                prev = {"sig": sig, "gid": r.gid, "book": r.book, "mkt": r.mkt, "pt": r.pt, "p1": r.p1, "p2": r.p2,
                        "first": r.ts, "last": r.ts, "src": r.src}
                out.append(prev)
    for r in out:
        del r["sig"]
    return out


def nn(v, nd=1):
    return None if v is None or pd.isna(v) else round(float(v), nd)


def load_prediction_inputs():
    path = f"{FWD}/prediction_inputs.csv"
    if not os.path.exists(path):
        return {}
    inputs = pd.read_csv(path, dtype=str)
    keys = ["model", "season", "muid", "run_ts_utc", "kind"]
    fields = inputs.columns.difference(keys, sort=False)
    return {key: {field: float(value) for field, value in row.items() if pd.notna(value)}
            for key, row in inputs.set_index(keys)[fields].iterrows()}


def drop_bad(pq, judged):
    """Remove quotes shown to be wrong (and held sign clashes) from what the page and its picks use.  The archive keeps them.
    A reversed spread arrives with a reversed moneyline, so both go."""
    if judged is None or pq.empty:
        return pq, 0
    v = judged[0]
    sign = v.reasons.fillna("").str.contains("SIGN|EXTREME")
    bad = v[((v.status == "INVALID") & ~v.reasons.fillna("").str.contains("EVENT_NOT_MATCHED|DUPLICATE_ROW")) | (v.status != "VALID") & sign]
    keys = set(zip(bad.obs_ts_utc, bad.pl_event, bad.book, bad.market))
    keys |= {(t, e, b, "moneyline") for t, e, b, m in set(zip(v[sign].obs_ts_utc, v[sign].pl_event, v[sign].book, v[sign].market)) if m == "spread"}
    out = np.array([k in keys for k in zip(pq.obs_ts_utc, pq.pl_event, pq.book, pq.market)], dtype=bool)
    return pq[~out].copy(), int(out.sum())


def main(fetch=True, days=3, quote_days=7, fetch_players=True):
    if fetch:
        try:
            n, quota = fetch_propline()
            print(f"propline: logged {n} quotes, {quota.get('X-Daily-Remaining')} requests left today")
        except Exception as e:
            print("propline pull failed (bundle is built from what is on disk):", str(e)[:120])
    now = utc_now()
    today = pd.Timestamp(now).tz_convert("America/New_York").date()
    os.makedirs(OUT, exist_ok=True)

    teams, tr_ts, split_ts = torvik_teams()
    sk = load_sked()
    sk_ts = dt.datetime.fromtimestamp(os.path.getmtime(f"{ROOT}/data/raw/torvik/sked/{SEASON}.csv"), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    p = pd.read_csv(f"{FWD}/predictions.csv", dtype=str).sort_values("run_ts_utc").drop_duplicates("muid", keep="last").set_index("muid")
    rs = pd.read_csv(f"{FWD}/ratings_sources.csv", dtype=str) if os.path.exists(f"{FWD}/ratings_sources.csv") else pd.DataFrame(columns=["ratings_snapshot", "source"])
    saved = set(rs[rs.source.str.startswith("current_copy")].ratings_snapshot)
    inputs = load_prediction_inputs()
    sp_path = f"{FWD}/spread_predictions.csv"
    sp_all = pd.read_csv(sp_path, dtype=str) if os.path.exists(sp_path) else pd.DataFrame(columns=["muid", "run_ts_utc"])
    # one shared rule decides which logged spread prediction counts, for the slate and for the record
    sp_games, sp_quarantined = spread_forward.select(sp_all.to_dict("records"), now, saved)

    # ---- slate: Torvik's schedule for today and the next few days, with the logged v1 signal
    d0, d1 = str(today), str(today + dt.timedelta(days=days))
    up = sk[(sk.date >= d0) & (sk.date <= d1)]
    ven = espn_venues(sorted(up.date.unique()))
    slate = []
    for r in up.itertuples():
        pr = p.loc[r.muid] if r.muid in p.index else None
        eid = pr.espn_id if pr is not None and isinstance(pr.espn_id, str) else None
        v = ven.get(eid, {})
        tl = str(r.tline) if isinstance(r.tline, str) else ""
        t_home_spread = None
        if "," in tl and r.gtype != 99:
            fav, num = tl.split(",")[0].rsplit(" ", 1)
            try:
                # Torvik writes "<favourite> -x.x"; store it as the HOME team's spread (negative = home favoured)
                t_home_spread = float(num) if fav.strip() == r.home else -float(num)
            except ValueError:
                pass
        d1g = r.gtype != 99 and not pd.isna(r.away_proj) and not pd.isna(r.home_proj)
        cf = str(r.confs).replace(" vs. ", " at ").split(" at ") if isinstance(r.confs, str) else [None, None]
        g = {"gid": r.muid, "date": r.date, "tip_utc": (pr.tip_utc if pr is not None and isinstance(pr.tip_utc, str) else v.get("tip_utc")),
             "away": r.away, "home": r.home, "neutral": int(r.neutral), "espn_id": eid,
             "away_conf": cf[0], "home_conf": cf[-1], "venue": v.get("venue"), "city": v.get("city"),
             "away_rk": int(r.away_rk) if d1g and r.away_rk else None, "home_rk": int(r.home_rk) if d1g and r.home_rk else None,
             "t_away": nn(r.away_proj) if d1g else None, "t_home": nn(r.home_proj) if d1g else None,
             "t_away_wp": nn(100 * r.away_wp) if d1g else None, "t_home_wp": nn(100 * r.home_wp) if d1g else None,
             "t_spread": t_home_spread if d1g else None, "t_total": nn(r.away_proj + r.home_proj) if d1g else None,
             "t_tempo": nn(r.tempo) if d1g else None, "t_line_text": tl or None, "d1": bool(d1g)}
        if pr is not None:
            g["v1"] = {"signal": nn(pr.signal, 2), "kind": pr.kind, "logged_utc": pr.run_ts_utc, "ratings_snapshot": pr.ratings_snapshot,
                       "ratings_source": "saved morning copy of Torvik ratings" if pr.ratings_snapshot in saved else "Torvik time-machine snapshot",
                       "away_games_in_inputs": nn(pr.t1_games_in_inputs, 0), "home_games_in_inputs": nn(pr.t2_games_in_inputs, 0)}
            key = (pr.model, pr.season, r.muid, pr.run_ts_utc, pr.kind)
            if key in inputs:
                g["v1"]["standardized_inputs"] = inputs[key]
        if r.muid in sp_games:
            g["spread1"] = spread_forward.slate_view(sp_games[r.muid], r.away, r.home)
        slate.append(g)

    # ---- next game for each team
    fut = sk[(sk.date >= d0) & (sk.played != 1)].sort_values("date")
    for r in fut.itertuples():
        for me, opp, loc in ((r.away, r.home, "vs" if r.neutral else "at"), (r.home, r.away, "vs")):
            if me in teams and "next" not in teams[me]:
                teams[me]["next"] = {"date": r.date, "opp": opp, "loc": loc, "gid": r.muid}

    # ---- quotes: PropLine snapshots, plus the repo's own DraftKings / Bovada / Kalshi logs and hand-uploaded 4codds rows
    judged = None
    try:
        judged = audit_hub.judge(ROOT)
    except Exception as error:
        print(f"quote checks skipped ({type(error).__name__}: {str(error)[:200]})")
    q = []
    polls = {}
    cutoff = str(pd.Timestamp(now).date() - dt.timedelta(days=max(0, quote_days - 1)))
    shards = sorted(p for p in (Path(PL_DIR) / "daily").glob("*.csv.gz") if quote_days == 0 or p.name[:10] >= cutoff)
    inputs = ([Path(QUOTES)] if os.path.exists(QUOTES) else []) + shards
    if inputs:
        frames = []
        for path in inputs:
            try:
                frames.append(pd.read_csv(path))
            except EOFError:
                # A collector can be appending the latest gzip member while the hub is refreshing.
                print(f"PropLine snapshot still being written: {path.name}")
        pq = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=QCOLS)
        polls["PropLine"] = sorted(pq.obs_ts_utc.unique())
        # exact team names (or a listed alias) only: a similar name is a different school
        sched = sk[sk.date >= "2026-11-01"]
        sched = pd.DataFrame({"gid": sched.muid.values, "date": sched.date.values, "away": sched.away.values, "home": sched.home.values,
                              "tip_utc": sched.muid.map(p.tip_utc.to_dict()).values, "neutral": sched.neutral.values, "espn_id": sched.muid.map(p.espn_id.to_dict()).values})
        found = IQ.match_events(pq.sort_values("obs_ts_utc").drop_duplicates("pl_event", keep="last")[["pl_event", "away", "home", "commence_utc"]], sched)
        cache = {r.pl_event: (r.gid, bool(r.swapped)) for r in found.itertuples()}
        pq, dropped = drop_bad(pq, judged)
        if dropped:
            print(f"quotes: {dropped} proven-bad quotes kept off the page (still in the archive)")
        pq["gid"] = pq.pl_event.map({event: match[0] for event, match in cache.items()})
        pq = pq[pq.gid.notna() & (pq.obs_ts_utc < pq.commence_utc)].copy()
        swap = pq.pl_event.map({event: match[1] for event, match in cache.items()}).fillna(False)
        spread = pq.market.eq("spread")
        pq.loc[swap & spread, "point"] *= -1
        switch = swap & pq.market.isin(["spread", "moneyline"])
        pq.loc[switch, ["price1", "price2"]] = pq.loc[switch, ["price2", "price1"]].to_numpy()
        q.append(pd.DataFrame({"ts": pq.obs_ts_utc, "gid": pq.gid, "book": pq.book, "mkt": pq.market, "pt": pq.point,
                               "p1": pq.price1, "p2": pq.price2, "src": "PropLine"}))
    old = os.path.join(PL_DIR, "totals.csv")            # totals saved earlier by the retired board fetcher (changes only)
    if os.path.exists(old):
        o = pd.read_csv(old)
        q.append(pd.DataFrame({"ts": o.obs_ts_utc, "gid": o.muid, "book": o.book, "mkt": "total", "pt": o.total,
                               "p1": o.over_price, "p2": o.under_price, "src": "PropLine"}))
        lp = os.path.join(PL_DIR, "last_poll.txt")
        polls["PropLine"] = sorted(set(polls.get("PropLine", [])) | set(o.obs_ts_utc) | ({open(lp).read().strip()} if os.path.exists(lp) else set()))
    ln = pd.read_csv(f"{FWD}/lines.csv", dtype={"espn_id": str})
    ln["provider"] = ln.provider.replace({"Draft Kings": "DraftKings"})
    e2m = {v: k for k, v in p.espn_id.dropna().items()}
    tips = p.tip_utc.to_dict()
    pre = ln[(ln.observed == "pre_tip") & ln.provider.isin(["DraftKings", "Bovada", "Kalshi"])].copy()
    pre["gid"] = pre.espn_id.map(e2m)
    pre = pre[pre.gid.notna()]
    pre = pre[pre.obs_ts_utc < pre.gid.map(tips).fillna("9999")]
    q.append(pd.DataFrame({"ts": pre.obs_ts_utc, "gid": pre.gid, "book": pre.provider, "mkt": "total", "pt": pre.total, "p1": pre.over_odds,
                           "p2": pre.under_odds, "src": pre.source.map({"espn": "ESPN odds log", "cbbd": "CBBD lines", "kalshi": "Kalshi API"})}))
    pol = pd.read_csv(f"{FWD}/polls.csv", dtype=str)
    polls["ESPN odds log"] = sorted(pol[pol.source == "espn"].obs_ts_utc)
    polls["Kalshi API"] = sorted(pol[pol.source == "kalshi"].obs_ts_utc)
    shop = f"{ROOT}/data/raw/4codds/price_shop.csv"
    if os.path.exists(shop):
        s = pd.read_csv(shop, dtype={"espn_id": str})
        for side, bk, pr_ in (("over", "over_book", "over_price"), ("under", "under_book", "under_price")):
            f = s[s[bk].isin(["FanDuel", "BetMGM", "DraftKings", "Caesars"])]
            q.append(pd.DataFrame({"ts": f.obs_ts_utc, "gid": f.muid, "book": f[bk], "mkt": "total", "pt": f.total,
                                   "p1": f[pr_] if side == "over" else np.nan, "p2": f[pr_] if side == "under" else np.nan,
                                   "src": "4codds export"}))
    allq = pd.concat(q, ignore_index=True)
    allq = allq[allq.pt.notna()]
    slate_ids = {g["gid"] for g in slate}
    keep = allq[allq.gid.isin(slate_ids) | allq.book.eq("FanDuel")]         # full history for the slate; FanDuel kept for every game (alert grader)
    qruns = runs(keep, ["gid", "book", "mkt", "src"])
    for r in qruns:
        for k in ("pt", "p1", "p2"):
            r[k] = nn(r[k], 1 if k == "pt" else 0)

    # ---- results (for grading alerts): finals from Torvik, tip time and DraftKings open/close from the forward log
    post = ln[(ln.observed == "post_game") & (ln.provider == "DraftKings")].drop_duplicates("espn_id", keep="last").set_index("espn_id")
    res = []
    for r in sk[(sk.played == 1) & sk.away_pts.notna() & (sk.gtype != 99)].itertuples():
        pr = p.loc[r.muid] if r.muid in p.index else None
        eid = pr.espn_id if pr is not None and isinstance(pr.espn_id, str) else None
        po = post.loc[eid] if eid in post.index else None
        res.append({"gid": r.muid, "date": r.date, "away": r.away, "home": r.home, "neutral": int(r.neutral),
                    "away_pts": int(r.away_pts), "home_pts": int(r.home_pts),
                    "tip_utc": pr.tip_utc if pr is not None and isinstance(pr.tip_utc, str) else None,
                    "dk_open_total": nn(po.open_total) if po is not None else None, "dk_close_total": nn(po.close_total) if po is not None else None})

    bundle = {"meta": {"kind": "cbb_hub_bundle", "version": 1, "season": SEASON, "built_utc": now, "slate_from": d0, "slate_to": d1,
                       "sources": {"Torvik ratings (T-Rank)": tr_ts, "Torvik schedule and projections": sk_ts, "Torvik four factors and splits": split_ts,
                                   "PropLine odds (last pull)": (polls.get("PropLine") or [None])[-1],
                                   "ESPN odds log (DraftKings, last pull)": (polls.get("ESPN odds log") or [None])[-1],
                                   "Kalshi (last pull)": (polls.get("Kalshi API") or [None])[-1],
                                   "Frozen v1 signal (last run)": p.run_ts_utc.max(),
                                   "Frozen spread v1 signal (last run)": sp_all.run_ts_utc.max() if len(sp_all) else None},
                       "notes": ["PropLine supplies no opening line on the free tier: the earliest logged quote is 'first observed'.",
                                 "Spreads are the home team's number: negative means the home team is favoured.",
                                 "The v1 signal is the frozen market-error signal for totals, in points. It is not a projected total."]},
              "slate": slate, "teams": teams, "quotes": qruns, "polls": polls, "results": res}
    games_for_ratings = sk[(sk.played == 1) & (sk.gtype != 99)].rename(
        columns={"away": "team1", "home": "team2", "away_pts": "t1_pts", "home_pts": "t2_pts"}
    ).assign(season=SEASON)
    path = os.path.join(ROOT, "data", "raw", "team_ratings", f"returning_minutes_{SEASON}.csv")
    use_roster_prior = os.path.exists(path)
    prior_years = [SEASON - 2, SEASON - 1]
    prior_games = pd.read_parquet(HISTORY, columns=GAME_COLUMNS, filters=[("season", "in", prior_years)])
    prior_games["date"] = pd.to_datetime(prior_games.date)
    try:
        ratings = make_snapshot(games_for_ratings, prior_games, SEASON, today, path if use_roster_prior else None)
    except (KeyError, TypeError, ValueError) as error:
        if not use_roster_prior:
            raise
        print(f"Independent ratings: preseason roster rejected ({error}); using the baseline")
        ratings = make_snapshot(games_for_ratings, prior_games, SEASON, today)
    if ratings:
        bundle["team_ratings"] = ratings
        # Display-only second opinion; logged before tip so it can be tested later.
        for game in slate:
            mine = project_game(ratings, game["away"], game["home"], bool(game.get("neutral")))
            if mine:
                game["mine"] = mine
        my_log = os.path.join(ROOT, "data", "raw", "leans", "my_projection.csv")
        print(f"my projections: {sum('mine' in g for g in slate)} slate games, "
              f"{log_my_projections(my_log, slate, ratings['trained_through'], now)} rows logged or updated")
        bundle["meta"]["sources"]["Independent team ratings"] = now
    rankings_path = Path(ROOT) / "data/raw/shootyhoops/rankings.json"
    if rankings_path.is_file():
        with rankings_path.open(encoding="utf-8") as stream:
            bundle["shootyhoops"] = comparisons = json.load(stream)
        bundle["meta"]["sources"]["ShootyHoops rankings (captured)"] = comparisons["captured_utc"]
    availability = read_snapshot(Path(PL_DIR) / "availability")
    if availability is not None:
        team_ids = pd.read_csv(Path(ROOT) / "data/processed/team_map.csv", dtype=str)
        id_map = dict(zip(team_ids.espn_team_id, team_ids.team))
        schools = set(teams) | set(sk.away.dropna()) | set(sk.home.dropna())
        aliases = {}
        for event in ven.values():
            for espn_team in event.get("espn_teams", []):
                team = id_map.get(str(espn_team.get("id", "")))
                if team:
                    for field in ("displayName", "shortDisplayName", "abbreviation"):
                        if espn_team.get(field):
                            aliases.setdefault(espn_team[field], set()).add(team)
        bundle["availability"] = attach_team_reports(availability, schools, id_map, aliases)
        bundle["meta"]["sources"]["PropLine availability (last pull)"] = availability["captured_utc"]
        # display-only availability scenarios from Torvik's public player files; logged privately before tip
        try:
            players = load_player_data(Path(ROOT) / "data/raw/torvik_players", SEASON, fetch=fetch_players)
            impact = build_player_impact(slate, bundle["availability"], players, now)
            if players:
                bundle["player_impact"] = impact
                bundle["meta"]["sources"]["Torvik player game logs (fetched)"] = players["fetched_utc"]
                logged = log_scenarios(Path(ROOT) / "data/raw/player_impact/scenarios.csv", slate, impact, now)
                print(f"player impact: {len(impact)} games with scenarios, {logged} scenario rows logged")
        except Exception as error:
            print(f"player impact skipped ({type(error).__name__}: {str(error)[:100]})")
    bundle["daily_parlay"] = daily_parlay(slate, qruns, now, d0)
    # ---- track record: frozen v1 leans against the market, and the daily parlay (logged privately, graded from finals)
    try:
        parlay_log = Path(ROOT) / "data/raw/parlay/daily_parlay_log.csv"
        log_parlay(parlay_log, bundle["daily_parlay"], now)
        # Torvik-FanDuel gap leans were retired on 2026-12-16 (no sign of an edge): nothing new is logged or graded.
        # The existing log, data/raw/leans/torvik_fanduel_gap.csv, is kept as it is.
        scores = {r["gid"]: (r["away"], r["home"], r["away_pts"], r["home_pts"]) for r in res}
        finals = {r["gid"]: r["away_pts"] + r["home_pts"] for r in res}
        ev_log = os.path.join(ROOT, "data", "raw", "leans", "fd_ev_flags.csv")
        flags = fd_ev_flags(slate, qruns, now)
        print(f"FanDuel +EV flags: {len(flags)} found in saved quotes for slate games, {log_ev_flags(ev_log, flags)} newly logged")
        every = pd.read_csv(f"{FWD}/predictions.csv", dtype=str).to_dict("records")
        # frozen spread v1: a permanent private ledger, fed from the whole quote archive (not the page's rolling window)
        spread_ledger = os.path.join(ROOT, "data", "raw", "leans", "spread_v1_ledger.csv")
        fd_spreads = spread_forward.fanduel_polls(PL_DIR, [(x.muid, x.date, x.away, x.home) for x in sk[sk.date >= "2026-12-01"].itertuples()])
        ledger, ledger_notes = spread_forward.update_ledger(spread_ledger, sp_games, fd_spreads,
                                                            {x["gid"]: (x["away_pts"], x["home_pts"]) for x in res}, now)
        spread_record = spread_forward.hub_view(ledger, sp_games, sp_quarantined)
        print(f"spread v1 ledger: {len(ledger)} rows, {sum(1 for x in ledger.values() if x.get('settled_utc'))} settled, "
              f"{len(sp_quarantined)} quarantined prediction rows" + "".join("\n  " + n for n in ledger_notes))
        bundle["track_record"] = {"built_utc": now,
                                  "v1": v1_leans(every, post.to_dict("index"), finals, qruns),
                                  "ev": ev_record(ev_log, {r["gid"]: (r["away_pts"], r["home_pts"]) for r in res}, qruns),
                                  "spread": spread_record,
                                  "parlay": parlay_record(parlay_log, scores)}
    except Exception as error:
        print(f"track record skipped ({type(error).__name__}: {str(error)[:100]})")
    # ---- independent audit: corrected grades, data health and diagnostics (never overwrites the original record above)
    try:
        added, revised = audit_hub.update_finals(Path(FWD) / "finals_2027.csv", res, f"Torvik schedule via hub export {now}")
        bundle["audit"] = audit_hub.build(ROOT, now, track=bundle.get("track_record", {}).get("v1"), judged=judged)
        print(f"audit: {len(bundle['audit']['bets'])} bet rows, {added} new finals, {revised} revised, alerts: "
              + (", ".join(a["code"] for a in bundle["audit"]["health"]["alerts"]) or "none"))
    except Exception as error:
        print(f"audit block skipped ({type(error).__name__}: {str(error)[:200]})")
    bundle["model_margin_watch"] = build_margin_watch(
        [Path(FWD) / "model_margin_forecasts.csv", Path(ROOT) / "data/raw/model_margin_forecasts.csv"], res
    )
    stamp = now.replace("-", "").replace(":", "")
    for name in ("cbb_hub_latest.json", f"cbb_hub_{stamp}.json"):
        with open(os.path.join(OUT, name), "w") as f:
            json.dump(bundle, f, separators=(",", ":"))
    pd.DataFrame(qruns).to_csv(os.path.join(OUT, "quotes_latest.csv"), index=False)
    pd.DataFrame([{k: v for k, v in g.items() if k != "v1"} | {"v1_signal": (g.get("v1") or {}).get("signal"), "v1_kind": (g.get("v1") or {}).get("kind")}
                  for g in slate]).to_csv(os.path.join(OUT, "slate_latest.csv"), index=False)
    size = os.path.getsize(os.path.join(OUT, "cbb_hub_latest.json")) // 1024
    print(f"hub bundle {now}: {len(slate)} slate games ({d0} to {d1}), {len(teams)} teams, {len(qruns)} quote runs, {len(res)} results, {size} KB")
    print("wrote", os.path.relpath(os.path.join(OUT, "cbb_hub_latest.json"), ROOT))


if __name__ == "__main__":
    a = sys.argv[1:]
    main(fetch="--no-fetch" not in a, days=int(a[a.index("--days") + 1]) if "--days" in a else 3,
         quote_days=int(a[a.index("--quote-days") + 1]) if "--quote-days" in a else 7)
