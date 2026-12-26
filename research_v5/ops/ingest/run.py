"""One ingestion pass.  Safe to repeat every hour: unchanged facts produce no new files."""
import collections
import datetime as dt
import fcntl
import gzip
import json
import math
import sys
import time
import traceback

import pandas as pd

from . import bundle, sources as S, tables as T
from .lookup import OPS, load_states, utc

AHEAD = 6                                                          # schedule horizon in days
LATE = "ValueError late snapshot"                                   # the contract's word for a receipt after the seal


def say(text):
    print(text, file=sys.stderr, flush=True)


def save_ratings(at, events):
    """Keep today's clean copy of Torvik's current ratings, under forward_log's own rule for when a copy is clean.  -> what happened"""
    # During a no-game evening UTC may already be tomorrow. Do not take
    # tomorrow's morning slot, even if save_window has no tip to bound it.
    at = T.ts(at)
    if not T.rating_clock_ok(at):
        return "no copy: outside the clean window for this UTC date (starts at 05:00 Eastern)"
    copies = T.rating_copies()
    if pd.Timestamp(S.et_day(at)) - T.DAY in copies:
        return "today's copy is held"
    from src import forward_log as F
    first, last = F.save_window(at, list(events.tip[events.date == pd.Timestamp(S.et_day(at))]))
    if not first <= pd.Timestamp(at) < last:
        return f"no copy: outside the clean window {first:%H:%M} to {last:%H:%M} UTC"
    status, body, _, got = S.http(f"https://barttorvik.com/{S.SEASON}_team_results.json")
    js = json.loads(body) if status == 200 else []
    if len(js) <= 300 or len(js[0]) < 45:
        raise RuntimeError(f"ratings: status {status}, {len(js)} teams")
    yesterday = events[(events.date == pd.Timestamp(S.et_day(at)) - T.DAY) & events.completed]
    if copies and gzip.open(copies[max(copies)][0]).read() == body and len(yesterday):
        return "no copy yet: Torvik's file has not moved since the last one although games were played yesterday"
    if not at <= pd.Timestamp(got) < last or S.et_day(got) != S.et_day(at) or T.ts(got).date() != at.date():
        return "no copy: the download ended outside the clean window"
    tag = "" if at.hour < F.CUR_MAX_HOUR_UTC else ".pretip"
    S.write(OPS / f"ratings/{at:%Y%m%dT%H%MZ}{tag}.json.gz", gzip.compress(body, mtime=math.ceil(got.timestamp())))   # receipt, rounded up
    return "saved today's copy"


def slate_inputs(slate, sched, box, rating, report, hist, checked):
    """(tables for the contract, input key, reasons the slate cannot be built, facts for the manifest).
    checked: when Torvik's file and each ESPN date were last read.  The receipt of the boxes as a batch is the time by which both had confirmed
    them, so a day without games still counts as looked at once it is over."""
    cutoff = pd.Timestamp(slate) - 4 * T.DAY
    expected, bad = T.coverage(report, cutoff)
    b = box[box.date <= cutoff]
    fixed = sorted({(c["date"], c["team1"], c["team2"]) for c in report["corrected"] if c["date"] <= str(cutoff.date())})
    source = "Torvik super_sked; ESPN clocks, halves, venues" + f"; {len(fixed)} of {len(b)} rows corrected: FGM and FGA of one team from {T.PLAYS}" * bool(fixed)
    r = rating[rating.rated < pd.Timestamp(slate)]
    unread = [d for d, t in checked["espn"].items() if d <= str(cutoff.date()) and str(S.et_day(t)) <= d]
    if unread or S.et_day(checked["torvik"]) <= cutoff.date():
        bad.append(f"not read again since the day ended: {', '.join(unread) or 'Torvik'}")
    batch = max([min(checked["torvik"], max(checked["espn"].values())), *b.received_utc])
    if S.et_day(S.now()) <= cutoff.date():
        bad.insert(0, f"cannot be built before {(cutoff + T.DAY).date()}")
    if len(r) == 0:
        bad.append("no clean ratings copy")
    drop = lambda d: d.drop(columns=[c for c in ("received_utc", "final_utc") if c in d])
    rows = lambda d: [T.plain(x) for x in d.to_dict("records")]
    key = bundle.input_key(rows(drop(sched[T.SCHEDULE])), T.sha(rows(drop(b))), T.sha(rows(drop(r))), [hist["sha256"], source])
    tables = dict(schedule=(sched, "ESPN events joined to Torvik schedule", max([batch, *sched.received_utc])), boxes=(b, source, batch),
                  ratings=(r, "Torvik current ratings, daily clean copies", r.received_utc.max() if len(r) else None),
                  history=((hist["sha256"], hist["rows"]), hist["source"], hist["received_utc"]))
    return tables, key, bad, dict(cutoff=cutoff, expected=expected, corrected=[" ".join([d, a, "at", h]) for d, a, h in fixed])


def newest(slate):
    """Newest revision of a slate -> (folder, meta, state file or None)."""
    old = bundle.revisions(slate)
    if not old:
        return None, {}, None
    files = [OPS / d / slate / f"{old[-1].name}.jsonl" for d in ("states", "rejected")]
    return old[-1], S.read_json(old[-1] / "meta.json", {}), next((f for f in files if f.exists()), None)


def build_slate(slate, sched, inputs):
    """Seal and publish a slate when something changed.  -> status entry"""
    tables, key, bad, day = inputs
    folder, meta, states = newest(slate)
    if bad:
        return dict(action="blocked", blocked=bad)
    now = S.now()
    tips = [utc(t) for t in sched.tip_utc if isinstance(t, str)]
    if tips and max(tips) <= now:
        return dict(action="all games have started")
    broken = states and bundle.outcome(bundle.read_states(states))
    if folder is None or meta.get("input_key") != key or broken and (broken == LATE or not broken.startswith("ValueError")):     # a clock or a crash, not the facts: try again
        used = tables["ratings"][0]
        meta = dict(input_key=key, ratings_vintages=sorted({str(d.date()) for d in used.rated}), box_corrections=day["corrected"])
        wait = max(utc(received) for _, _, received in tables.values()) - S.now()
        time.sleep(min(2., max(0., wait.total_seconds())))          # the ratings receipt is rounded up to a whole second: never seal before it
        folder, states = bundle.seal(OPS / "bundles" / slate, tables, complete_through=day["cutoff"].date(), expected=day["expected"], meta=meta), None
    elif states:
        if broken:
            return dict(action="rejected", revision=folder.name, refused=broken)
        return dict(action="unchanged", revision=folder.name)
    path, rows, refused = bundle.publish_states(bundle.materialise(folder), slate)
    say(f"{slate}: {folder.name} {sum(r['status'] == 'ready' for r in rows)} of {len(rows)} ready {refused}")
    return dict(action="rejected" if refused else "sealed", revision=folder.name, file=str(path.relative_to(OPS)),
                file_sha256=bundle.file_sha(path), published_utc=S.iso(S.now()), refused=refused)


def name_map(teams, events, ids):
    """{normalised spelling: Torvik name}: Torvik's names, the project's PropLine aliases and ESPN's full names.  Ambiguous ones are left out."""
    from src.integrity.quotes import ALIASES, norm_team
    found = collections.defaultdict(set)
    canon = {norm_team(t): t for t in teams}
    for t in teams:
        found[norm_team(t)].add(t)
    for feed, name in ALIASES.items():
        if norm_team(name) in canon:
            found[norm_team(feed)].add(canon[norm_team(name)])
    for side in ("away", "home"):
        for i, n in set(zip(events[side + "_id"], events[side + "_name"])):
            if i in ids and isinstance(n, str):
                found[norm_team(n)].add(ids[i])
    return {k: next(iter(v)) for k, v in sorted(found.items()) if len(v) == 1}, sorted(k for k, v in found.items() if len(v) > 1)


def game_records(sched, slates, today):
    """One entry per listed game with its newest state or the reason it has none."""
    last = {}
    for slate in slates:
        folder, _, path = newest(slate)
        for s in bundle.read_states(path) if path else []:
            last[s["game_id"]] = s
    held = load_states(None)
    out = []
    for r in sched.to_dict("records"):
        slate, s, good = str(r["date"].date()), last.get(r["game_id"]), held.get(r["game_id"])
        if good:
            status, reason = "ready", ""
        elif not r["scheduled"]:
            status, reason = "off", r["detail"]
        elif s and slate in slates:
            status, reason = "abstain", s["reason"] or "withdrawn"
        elif r["date"].date() < today:
            status, reason = "past", "no state was made before the game"
        else:
            status, reason = "abstain", "; ".join(slates.get(slate, {}).get("blocked", [])[:3]) or f"cannot be built before {r['date'].date() - dt.timedelta(3)}"
        text = lambda v: v if isinstance(v, str) else None
        out.append(dict(game_id=r["game_id"], muid=text(r["muid"]), date=slate, tip_utc=text(r["tip_known"]), team1=text(r["team1"]), team2=text(r["team2"]),
                        neutral=bool(r["neutral"] == 1 or r["espn_neutral"] == 1), torvik_neutral=None if r["neutral"] != r["neutral"] else int(r["neutral"]),
                        espn_away=text(r["away_name"]), espn_home=text(r["home_name"]), game_type=text(r["game_type"]), scheduled=bool(r["scheduled"]), status=status,
                        reason=reason, detail=r["detail"], state=good and dict(asof=good["asof"], state_sha256=good["state_sha256"], ratings=[x["rated"] for x in good["ratings"]])))
    return out


def ingest(days=4):
    start, today = S.now(), S.et_day(S.now())
    before = S.read_json(OPS / "ingest_status.json", {})
    steps, errors, warn = dict(before.get("last_success", {})), {}, []

    def step(name, f, fatal=True):
        try:
            out = f()
            steps[name] = S.iso(S.now())
            return out
        except Exception as e:                                      # every step is reported; a later run tries again
            errors[name] = f"{type(e).__name__}: {str(e)[:300]}"
            say(traceback.format_exc())
            if fatal:
                raise

    status = dict(started_utc=S.iso(start), today_et=str(today))
    try:
        step("frozen_weights", bundle.frozen_weights)
        e = step("espn_schedule", lambda: S.espn_schedule(today, AHEAD), fatal=False)
        if e is None:
            e = S.espn_schedule(today, AHEAD, refresh=False)        # what is held; a date never read stops the run
        status["ratings_copy"] = step("ratings_copy", lambda: save_ratings(S.now(), e), fatal=False)
        got = step("torvik_schedule", S.torvik_schedule, fatal=False) or S.torvik_schedule(refresh=False)
        g, sked_received, sked_checked = got
        ids, receipts = S.team_ids(), T.Receipts()
        done = e[e.completed & e.home_id.isin(ids) & e.away_id.isin(ids)]
        summary, calls, failed = step("espn_summaries", lambda: S.summaries(done, today))
        if failed:
            warn.append(f"{failed} of {calls} ESPN summaries failed")
        box, side, report = step("boxes", lambda: T.boxes(g, sked_received, e, summary, ids, receipts))
        sched = step("schedule", lambda: T.schedule(g, sked_received, e, ids, receipts, today - 2 * dt.timedelta(1), today + dt.timedelta(AHEAD)))
        receipts.save()
        T.log_corrections(report["corrected"])
        S.write(OPS / "final_clocks.csv", side.to_csv(index=False))
        excluded = []
        copies = T.rating_copies(excluded=excluded)
        status["excluded_ratings_clocks"] = excluded
        rating = step("ratings", lambda: T.ratings(pd.Timestamp(today) - 4 * T.DAY, copies))
        hist = step("history", lambda: T.history(bundle.put))
        checked = dict(torvik=sked_checked, espn=e.attrs["checked"])
        slates = {}
        for k in range(AHEAD + 1):
            slate = str(today + dt.timedelta(k))
            games = sched[(sched.date == pd.Timestamp(slate)) & sched.scheduled]
            if len(games) == 0:
                slates[slate] = dict(action="no D1 games", scheduled=0)
                continue
            if k >= days:
                slates[slate] = dict(action="later", scheduled=len(games), blocked=[f"cannot be built before {today + dt.timedelta(k - 3)}"])
                continue
            try:
                inputs = slate_inputs(slate, games, box, rating, report, hist, checked)
                slates[slate] = dict(build_slate(slate, games, inputs), scheduled=len(games))
                if slates[slate].get("refused"):
                    errors["slate " + slate] = slates[slate]["refused"]
            except Exception as err:
                errors["slate " + slate] = f"{type(err).__name__}: {str(err)[:300]}"
                say(traceback.format_exc())
                slates[slate] = dict(action="failed", scheduled=len(games), blocked=[errors["slate " + slate]])
        if not any(k.startswith("slate") for k in errors):
            steps["slates"] = S.iso(S.now())
        games = step("identity", lambda: game_records(sched, slates, today))
        teams = sorted(set(g.team1) | set(g.team2))
        names, ambiguous = name_map(teams, e, ids)
        S.write(OPS / "identity.json", json.dumps(dict(generated_utc=S.iso(S.now()), names=names, ambiguous_names=ambiguous, games=games), indent=1))
        for slate, s in slates.items():
            mine = [x for x in games if x["date"] == slate and x["scheduled"]]
            ready = [x for x in mine if x["status"] == "ready"]
            folder, _, path = newest(slate)
            rows = bundle.read_states(path) if path else []
            s["newest_revision"] = folder and dict(name=folder.name, games=len(rows), ready=sum(x["status"] == "ready" for x in rows), refused=bundle.outcome(rows))
            s.update(ready=len(ready), abstentions=dict(collections.Counter(x["reason"] for x in mine if x["status"] != "ready")),
                     details=dict(collections.Counter(x["detail"] for x in mine if x["detail"])), not_played=sum(x["date"] == slate and not x["scheduled"] for x in games),
                     newest_state_utc=max((x["state"]["asof"] for x in ready), default=None), revisions=len(bundle.revisions(slate)),
                     ratings_vintage=sorted({v for x in ready for v in x["state"]["ratings"]}))
        fixed = sorted({f"{c['date']} {c['team1']} at {c['team2']}" for c in report["corrected"]})
        problems = {k: v for k, v in report.items() if k != "espn_final_dates"}
        status.update(slates=slates, box_corrections=dict(count=len(fixed), games=fixed, unresolved=sum(not x["resolved"] for x in report["incoherent"]), source=T.PLAYS),
                      days_without_d1_games=[k for k, v in slates.items() if v["action"] == "no D1 games"], finals=dict(torvik=report["torvik_finals"], espn=report["espn_finals"], reconciled=len(box)), reconciliation=problems,
                      final_clock_sources=side.final_source.value_counts().to_dict(), box_sources=side.box_source.value_counts().to_dict(),
                      ratings=dict(newest_effective_day=str(max(copies).date()) if copies else None, copies=len(copies), missing_days=T.missing_days(copies, today)),
                      unmapped_teams=[t for t in teams if t not in set(ids.values())], ambiguous_names=ambiguous, torvik_received_utc=sked_received)
    except Exception as e:
        errors.setdefault("run", f"{type(e).__name__}: {str(e)[:300]}")
        say(traceback.format_exc())
        status = {**{k: v for k, v in before.items() if k not in ("errors", "warnings")}, **status}
    status.update(ok=not errors, errors=errors, warnings=warn, last_success=steps, finished_utc=S.iso(S.now()))
    if not errors:
        status["last_ok_utc"] = status["finished_utc"]
    elif "last_ok_utc" in before:
        status["last_ok_utc"] = before["last_ok_utc"]
    S.write(OPS / "ingest_status.json", json.dumps(status, indent=1, default=str))
    short = {k: dict(action=v["action"], scheduled=v["scheduled"], ready=v.get("ready"), revision=v.get("revision"), sha256=v.get("file_sha256"),
                     published_utc=v.get("published_utc")) for k, v in status.get("slates", {}).items() if v["scheduled"]}
    with (OPS / "ingest_log.jsonl").open("a") as f:
        f.write(json.dumps(dict(started_utc=status["started_utc"], finished_utc=status["finished_utc"], ok=status["ok"], errors=errors, warnings=warn,
                                ratings_copy=status.get("ratings_copy"), finals=status.get("finals"), slates=short)) + "\n")
    line = "; ".join(f"{k} {v['action']} {v['ready'] or 0}/{v['scheduled']}" for k, v in short.items())
    return not errors, f"ingest {'ok' if not errors else 'FAILED ' + json.dumps(errors)}: {line}"


def main(days=4):
    OPS.mkdir(parents=True, exist_ok=True)
    with (OPS / "ingest.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("ingest: another run holds the lock, nothing done")
            return 0
        ok, line = ingest(days)
    print(line)
    return 0 if ok else 1
