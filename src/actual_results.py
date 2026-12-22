"""Capture what actually happened and judge both frozen models on it.  Needs no hub, no key and no private file.

    python src/actual_results.py            # capture, then judge
    python src/actual_results.py capture
    python src/actual_results.py judge      # grade from the saved logs only

Capture (ESPN, append-only; a row is added only when something is new or changed)
  data/forward/finals_espn.csv    final score or cancellation of every predicted game
  data/forward/spread_lines.csv   DraftKings point spreads with prices: before tip, and ESPN's own open/close afterwards
Judge (rebuilt from the logs on every run)
  data/forward/judged_bets.csv    one row per qualifying bet and record
  reports/actual_results.md       the running record, last results, open bets and problems

Prediction rules, thresholds and the frozen models are only read here.  Scores come from ESPN and are compared with Torvik's
(data/forward/finals_2027.csv).  FanDuel prices are private and are graded by the hub export; DraftKings is the second book."""
import datetime as dt
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_espn_v2 as E2                                           # noqa: E402
from integrity import grading as G, live, quotes as IQ, records as R  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FWD = ROOT / "data/forward"
ET = "America/New_York"
FINAL_COLS = ["obs_ts_utc", "espn_id", "gid", "game_date", "away", "home", "status", "away_pts", "home_pts", "periods"]
SPREAD_COLS = ["obs_ts_utc", "espn_id", "gid", "observed", "provider", "home_point", "home_price", "away_point", "away_price", "feed_spread",
               "open_home_point", "open_home_price", "open_away_price", "close_home_point", "close_home_price", "close_away_price"]
VOID = {"STATUS_CANCELED", "STATUS_FORFEIT", "STATUS_ABANDONED"}
DK = {"DraftKings", "Draft Kings"}


# ----------------------------------------------------------------------------- what was predicted
def predicted(fwd=FWD):
    """One row per game with a prediction logged before tip, in the schedule's orientation (home = second team)."""
    p = pd.concat([pd.read_csv(fwd / c["log"], dtype=str) for c in R.MODELS.values()], ignore_index=True)
    p = p[p.kind == "prospective"].sort_values("run_ts_utc")
    last = p.drop_duplicates("muid", keep="last").set_index("muid")
    for c in ("espn_id", "tip_utc"):
        last[c] = p.dropna(subset=[c]).drop_duplicates("muid", keep="last").set_index("muid")[c]
    return last.reset_index().rename(columns={"muid": "gid", "team1_away": "away", "team2_home": "home"})[["gid", "espn_id", "game_date", "away", "home", "tip_utc"]]


def team_ids(root=ROOT):
    m = pd.read_csv(root / "data/processed/team_map.csv", dtype=str)
    return dict(zip(m.team, m.espn_team_id))


def log(path, cols):
    return pd.read_csv(path, dtype={"espn_id": str}) if path.exists() else pd.DataFrame(columns=cols)


def add(path, rows, cols, same):
    """Append rows that differ from the newest saved row with the same key.  -> how many were added."""
    if not rows:
        return 0
    old = log(path, cols)
    tag = lambda r: tuple("" if r.get(c) is None or r.get(c) != r.get(c) else f"{r[c]:g}" if isinstance(r[c], (int, float, np.number)) else str(r[c]) for c in cols if c not in ("obs_ts_utc",))
    key = lambda r: tuple(str(r[c]) for c in same)
    have = {key(r): tag(r) for r in old.to_dict("records")}
    new = [r for r in rows if have.get(key(r)) != tag(r)]
    if new:
        pd.DataFrame(new, columns=cols).to_csv(path, mode="a", header=not path.exists(), index=False)
    return len(new)


# ----------------------------------------------------------------------------- ESPN
def scoreboard(day):
    js = E2.fetch(E2.SB.format(d=day.strftime("%Y%m%d")))
    return js.get("events", []) if isinstance(js, dict) else None


def final_row(event, game, ids, now):
    """ESPN's result for one game, turned to the schedule's orientation, or None while it is not over."""
    c = event["competitions"][0]
    kind = c["status"]["type"]
    name = kind.get("name") or ""
    base = {"obs_ts_utc": now, "espn_id": str(event["id"]), "gid": game.gid, "game_date": game.game_date, "away": game.away, "home": game.home,
            "status": name, "away_pts": None, "home_pts": None, "periods": c["status"].get("period")}
    if name in VOID:
        return base
    if not kind.get("completed") or name == "STATUS_POSTPONED":
        return None
    got = {str(t["team"]["id"]): t.get("score") for t in c["competitors"]}
    a, h = got.get(ids.get(game.away)), got.get(ids.get(game.home))
    if a is None or h is None:                                      # one team is not in the id table: the other one settles it
        side = {t["homeAway"]: t for t in c["competitors"]}
        known = next((s for s, t in side.items() if str(t["team"]["id"]) in (ids.get(game.away), ids.get(game.home))), None)
        if known is None:
            return None
        flip = (str(side[known]["team"]["id"]) == ids.get(game.home)) != (known == "home")
        a, h = side["home" if flip else "away"].get("score"), side["away" if flip else "home"].get("score")
    try:
        a, h = int(a), int(h)
    except (TypeError, ValueError):
        return None
    return None if a == h or min(a, h) <= 0 else {**base, "away_pts": a, "home_pts": h}


def side_of(item, who, when):
    """(point, price) of one team at one moment: when = current | open | close."""
    t = item.get(who + "TeamOdds") or {}
    b = t.get(when) or {}
    pt, pr = E2.num(b.get("pointSpread")), E2.num(b.get("spread"))
    if when == "current" and pr is None:
        pr = E2.num({"american": t.get("spreadOdds")}) if t.get("spreadOdds") is not None else None
    return pt, pr


def spread_row(item, game, flip, pre, now):
    """One DraftKings spread, home = the schedule's second team.  Nothing is filled in: a missing number stays empty."""
    v = {w: {s: side_of(item, s, w) for s in ("home", "away")} for w in ("current", "open", "close")}
    feed = item.get("spread")
    if v["current"]["home"][0] is None and feed is not None:        # older rows carry only the home team's number
        v["current"] = {"home": (float(feed), v["current"]["home"][1]), "away": (-float(feed), v["current"]["away"][1])}
    h, a = ("away", "home") if flip else ("home", "away")
    if v["current"]["home"][0] is None and v["close"]["home"][0] is None:
        return None
    return {"obs_ts_utc": now, "espn_id": game.espn_id, "gid": game.gid, "observed": "pre_tip" if pre else "post_game", "provider": "DraftKings",
            "home_point": v["current"][h][0], "home_price": v["current"][h][1], "away_point": v["current"][a][0], "away_price": v["current"][a][1],
            "feed_spread": None if feed is None else -float(feed) if flip else float(feed),
            "open_home_point": v["open"][h][0], "open_home_price": v["open"][h][1], "open_away_price": v["open"][a][1],
            "close_home_point": v["close"][h][0], "close_home_price": v["close"][h][1], "close_away_price": v["close"][a][1]}


def capture(fwd=FWD, now=None):
    now = pd.Timestamp(now or dt.datetime.now(dt.timezone.utc))
    stamp, today = now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.tz_convert(ET).date()
    g = predicted(fwd)
    g = g[g.espn_id.notna()]
    ids, byid = team_ids(), {r.espn_id: r for r in g.itertuples()}
    done = set(log(fwd / "finals_espn.csv", FINAL_COLS).espn_id)
    day = pd.to_datetime(g.game_date).dt.date
    due = {d for d, i in zip(day, g.espn_id) if d <= today and (i not in done or d >= today - dt.timedelta(days=3))}
    ahead = {d for d in day if today <= d <= today + dt.timedelta(days=4)}
    with ThreadPoolExecutor(6) as ex:
        days = sorted(due | ahead)
        boards = dict(zip(days, ex.map(scoreboard, days)))
    down = [str(d) for d, b in boards.items() if b is None]
    events = {str(e["id"]): e for b in boards.values() for e in b or []}
    rows = [final_row(e, byid[i], ids, stamp) for i, e in events.items() if i in byid]
    finals = add(fwd / "finals_espn.csv", [r for r in rows if r], FINAL_COLS, ["espn_id"])

    # spreads: every upcoming game each time, and one after-game record per finished game since the spread model was frozen
    sp = log(fwd / "spread_lines.csv", SPREAD_COLS)
    have = set(sp[sp.observed == "post_game"].espn_id)
    over = set(log(fwd / "finals_espn.csv", FINAL_COLS).espn_id)
    home_id = {i: next((str(t["team"]["id"]) for t in e["competitions"][0]["competitors"] if t["homeAway"] == "home"), None) for i, e in events.items()}
    jobs = []
    for r in g.itertuples():
        tip = pd.Timestamp(r.tip_utc) if isinstance(r.tip_utc, str) else None
        if r.espn_id in events and tip is not None:
            tip = max(tip, pd.Timestamp(events[r.espn_id]["date"])) if tip <= now else min(tip, pd.Timestamp(events[r.espn_id]["date"]))
        if tip is not None and now < tip <= now + pd.Timedelta(days=4):
            jobs.append((r, True))
        elif r.espn_id in over and r.espn_id not in have and r.game_date >= "2026-12-09":
            jobs.append((r, False))
    flips = {}
    for r, _ in jobs:                                                # is ESPN's home team the schedule's first team?
        hid = home_id.get(r.espn_id)
        flips[r.espn_id] = hid is not None and (hid == ids.get(r.away) or (ids.get(r.home) is not None and hid != ids.get(r.home)))
    missing_board = sorted({r.game_date for r, _ in jobs if r.espn_id not in home_id})
    for d in missing_board:                                          # older finished games: read their day once for the orientation
        for e in scoreboard(pd.Timestamp(d).date()) or []:
            hid = next((str(t["team"]["id"]) for t in e["competitions"][0]["competitors"] if t["homeAway"] == "home"), None)
            r = byid.get(str(e["id"]))
            if r is not None:
                home_id[r.espn_id] = hid
                flips[r.espn_id] = hid is not None and (hid == ids.get(r.away) or (ids.get(r.home) is not None and hid != ids.get(r.home)))
    jobs = [(r, pre) for r, pre in jobs if r.espn_id in home_id]     # orientation unknown: skip, never guess
    with ThreadPoolExecutor(12) as ex:
        got = list(ex.map(lambda j: E2.fetch(E2.ODDS.format(i=j[0].espn_id)), jobs))
    out, failed = [], 0
    for (r, pre), js in zip(jobs, got):
        if js == "FAILED":
            failed += 1
            continue
        for it in (js or {}).get("items", []):
            if (it.get("provider") or {}).get("name") in DK:
                row = spread_row(it, r, flips[r.espn_id], pre, stamp)
                if row:
                    out.append(row)
                break
    n = add(fwd / "spread_lines.csv", out, SPREAD_COLS, ["espn_id", "observed"])
    print(f"actual results {stamp}: {finals} finals added or revised, {n} spread rows added from {len(jobs)} games"
          + (f", {failed} odds requests failed" if failed else "") + (f", scoreboard unavailable for {', '.join(down)}" if down else ""))


# ----------------------------------------------------------------------------- judging
def scores(fwd=FWD):
    """gid -> (away, home), plus the games where the two score sources disagree, and the cancelled ones."""
    e = log(fwd / "finals_espn.csv", FINAL_COLS).drop_duplicates("espn_id", keep="last")
    espn = {r.gid: (int(r.away_pts), int(r.home_pts)) for r in e.itertuples() if r.home_pts == r.home_pts and r.home_pts is not None}
    void = {r.gid for r in e.itertuples() if r.status in VOID}
    t = pd.read_csv(fwd / "finals_2027.csv")
    torvik = {r.gid: (int(r.away_pts), int(r.home_pts)) for r in t.itertuples()}
    both = set(espn) & set(torvik)
    return {**torvik, **espn}, {"espn": len(espn), "both": len(both), "differ": sorted(g for g in both if espn[g] != torvik[g]), "torvik_only": set(torvik) - set(espn), "void": void,
                                "espn_scores": espn, "torvik_scores": torvik}


def dk_spreads(fwd=FWD, tips=None):
    """DraftKings spreads before tip in the validated-quote layout, keyed by (gid, 'DraftKings')."""
    d = log(fwd / "spread_lines.csv", SPREAD_COLS)
    d = d.assign(raw_row=np.arange(2, len(d) + 2))[lambda x: x.observed == "pre_tip"]
    if d.empty:
        return {}, d
    q = pd.DataFrame({"gid": d.gid, "book": "DraftKings", "market": "spread", "ts": pd.to_datetime(d.obs_ts_utc, utc=True), "obs_ts_utc": d.obs_ts_utc, "point": d.home_point,
                      "price1": d.home_price, "price2": d.away_price, "raw_file": "spread_lines.csv", "raw_row": d.raw_row, "status": IQ.VALID, "reasons": "", "flags": ""})
    tip = pd.to_datetime(q.gid.map(tips or {}), utc=True)
    for hit, status, why in ((q.price1.isna() | q.price2.isna(), IQ.INVALID, "PRICE_MISSING_OR_IMPOSSIBLE"), (q.point.isna(), IQ.INVALID, "POINT_MISSING_OR_IMPOSSIBLE"),
                             ((d.away_point.notna() & (d.away_point != -d.home_point)).values, IQ.INVALID, "OPPOSING_SPREADS_DISAGREE"),
                             ((d.feed_spread.notna() & (np.sign(d.feed_spread) * np.sign(d.home_point) < 0)).values, IQ.QUARANTINED, "SIGN_DISAGREES_WITHIN_FEED"),
                             (q.ts >= tip, IQ.INVALID, "AFTER_TIP")):
        q.loc[np.asarray(hit, bool), ["status", "reasons"]] = [status, why]
    return {k: x.sort_values("ts") for k, x in q.groupby(["gid", "book"], sort=False)}, q


def closing_spreads(fwd=FWD):
    """ESPN's after-game DraftKings open and close by gid, and the games whose opener was dropped: an "opening" spread that is
    the closing one with its sign changed is a listing with the teams reversed, not a price."""
    sl = log(fwd / "spread_lines.csv", SPREAD_COLS)
    d = sl[sl.observed == "post_game"].drop_duplicates("gid", keep="last").set_index("gid").copy()
    o, c = (pd.to_numeric(d[f"{k}_home_point"], errors="coerce") for k in ("open", "close"))
    bad = sorted(d.index[np.asarray(IQ._reversed(o, c), bool)]) if len(d) else []
    d.loc[bad, ["open_home_point", "open_home_price", "open_away_price"]] = np.nan
    return d, bad


def judge(fwd=FWD, out=None, now=None):
    now = pd.Timestamp(now or dt.datetime.now(dt.timezone.utc))
    logs = {m: pd.read_csv(fwd / c["log"], dtype=str) for m, c in R.MODELS.items()}
    fin, info = scores(fwd)
    g = predicted(fwd).set_index("gid")
    sq, _ = dk_spreads(fwd, g.tip_utc.dropna().to_dict())
    tq, _ = R.espn_totals(fwd / "lines.csv", logs["totals_v1"])
    ln = pd.read_csv(fwd / "lines.csv", dtype={"espn_id": str})
    tp = ln[(ln.observed == "post_game") & ln.provider.isin(DK)].drop_duplicates("espn_id", keep="last").set_index("espn_id")
    spost, info["reversed_open"] = closing_spreads(fwd)
    bets = []
    for m, quotes in (("spread_v1", sq), ("totals_v1", tq)):
        b = R.attach(m, R.select(m, logs[m]), quotes, fin, book="DraftKings")
        b = b[b.record.isin(["original", "gameday"])].copy()
        for k in ("open", "close"):
            if m == "totals_v1":
                e = b.event_id.str.replace("cbb:", "", regex=False)
                over = b.side == "over"
                line, price = e.map(tp[f"{k}_total"]), np.where(over, e.map(tp[f"{k}_over"]), e.map(tp[f"{k}_under"]))
            else:
                home = b.side == "home"
                hp = pd.to_numeric(b.gid.map(spost[f"{k}_home_point"]), errors="coerce")
                line, price = np.where(home, hp, -hp), np.where(home, b.gid.map(spost[f"{k}_home_price"]), b.gid.map(spost[f"{k}_away_price"]))
            b[f"dk_{k}_line"], b[f"dk_{k}_price"] = line, price
            z = [G.grade(R.MODELS[m]["market"], s, x, p, a, h, void=i in info["void"]) for i, s, x, p, a, h in zip(b.gid, b.side, b[f"dk_{k}_line"], b[f"dk_{k}_price"], b.away_pts, b.home_pts)]
            b[f"dk_{k}_outcome"], b[f"dk_{k}_profit"] = [x[0] for x in z], [x[1] for x in z]
        void = b.gid.isin(info["void"])
        b.loc[void, "entry_outcome"], b.loc[void, "entry_profit"] = "VOID", 0.0
        b["score_source"] = np.where(b.gid.isin(info["espn_scores"]), np.where(b.gid.isin(info["torvik_scores"]), "ESPN and Torvik", "ESPN"), np.where(b.gid.isin(info["torvik_scores"]), "Torvik only", ""))
        bets.append(b)
    keep = ["model", "record", "gid", "event_id", "game_date", "tip_utc", "away", "home", "neutral", "logged_utc", "ratings_snapshot", "signal", "side", "pick", "away_pts", "home_pts", "score_source", "entry_basis",
            "entry_line", "entry_price", "entry_seen_utc", "entry_outcome", "entry_profit"] + [f"dk_{k}_{x}" for k in ("open", "close") for x in ("line", "price", "outcome", "profit")]
    d = pd.concat(bets, ignore_index=True)[keep].sort_values(["model", "record", "game_date", "gid"])
    d.to_csv(fwd / "judged_bets.csv", index=False)
    d.attrs["fwd"] = fwd
    (out or ROOT / "reports/actual_results.md").write_text(report(d, info, g, now), encoding="utf-8")
    print(f"judged {d.home_pts.notna().sum()} of {len(d)} rows; {len(info['differ'])} score disagreements between ESPN and Torvik")
    return d, info


def line_record(d, k):
    x = d[d[f"{k}_outcome"].isin(G.SETTLED)]
    if x.empty:
        return None
    w, l, p, u = (x[f"{k}_outcome"] == "W").sum(), (x[f"{k}_outcome"] == "L").sum(), (x[f"{k}_outcome"] == "P").sum(), x[f"{k}_profit"].sum()
    lo, hi = live.date_boot(x[f"{k}_profit"], x.game_date)[0]
    return f"{w}-{l}" + (f"-{p}" if p else ""), f"{100 * w / max(w + l, 1):.1f}%", f"{u:+.2f}", f"{100 * u / len(x):+.1f}%", f"{lo:+.1f} to {hi:+.1f}%", len(x)


def report(d, info, games, now):
    name = {"spread_v1": "Spread v1", "totals_v1": "Totals v1"}
    show = lambda r, l: f"{r.pick} {l:+g}" if r.model == "spread_v1" else f"{r.pick} {l:g}"
    md = [f"# Actual results\n\nJudged {now.tz_convert(ET):%B %-d, %Y, %-I:%M %p} ET from final scores and DraftKings lines. Nothing here depends on the hub.\n"]
    for m in ("spread_v1", "totals_v1"):
        x = d[d.model == m]
        md.append(f"## {name[m]}\n\n| Record | Line used | W-L | Win rate | Units | Return | 95% range | Bets |\n|---|---|--:|--:|--:|--:|--:|--:|")
        for rec, rn in (("original", "Earliest prediction"), ("gameday", "Game day")):
            for k, kn in (("entry", "First line seen after the prediction"), ("dk_open", "Opening line"), ("dk_close", "Closing line")):
                z = line_record(x[x.record == rec], k)
                md.append(f"| {rn} | {kn} | " + (" | ".join(map(str, z)) if z else "none graded yet | | | | | ") + " |")
        md.append("")
    md.append("The two records of a model share most of their games, so never add them. One unit per bet at the listed price; no bet was necessarily placed.\n")
    o = d[d.record == "original"]
    done = o[o.home_pts.notna()]
    if len(done):
        last = done.game_date.max()
        md.append(f"## Latest results: {last}\n\n| Game | Pick | Final | Closing line result | Units |\n|---|---|--:|---|--:|")
        for r in done[done.game_date == last].itertuples():
            res = {"W": "Win", "L": "Loss", "P": "Push"}.get(r.dk_close_outcome, "No line")
            md.append(f"| {r.away} vs {r.home} | {show(r, r.dk_close_line) if r.dk_close_line == r.dk_close_line else r.pick} | {r.away_pts:.0f}-{r.home_pts:.0f} | {res} | {'' if r.dk_close_profit != r.dk_close_profit or r.dk_close_profit is None else f'{r.dk_close_profit:+.2f}'} |")
        md.append("")
    today = str(now.tz_convert(ET).date())
    late = o[o.home_pts.isna() & (o.game_date < today) & ~o.gid.isin(info["void"])]
    waiting = o[o.home_pts.isna() & (o.game_date >= today)]
    past = games[(games.game_date < today)]
    unscored = [g for g in past.index if g not in info["espn_scores"] and g not in info["torvik_scores"] and g not in info["void"]]
    try:
        import model_dataset
        cov = model_dataset.coverage(model_dataset.build(d.attrs["fwd"]))
        md.append("## Data collected for the next model version\n\n| Model | Finished games with a closing line | Also with that day's inputs saved |\n|---|--:|--:|\n"
                  + "\n".join(f"| {n} | {cov[k]['result_and_line']:,} | {cov[k]['with_inputs']:,} |" for k, n in (("spread", "Spread"), ("totals", "Totals"))) + "\n")
    except Exception as error:                                       # a count must never stop the grading
        print(f"data counts skipped ({type(error).__name__}: {str(error)[:120]})")
    md.append("## Checks\n")
    md.append(f"- Final scores from both ESPN and Torvik: {info['both']:,} predicted games. They disagree on {len(info['differ'])}." + "".join(f"\n  - {g}: ESPN {info['espn_scores'][g][0]}-{info['espn_scores'][g][1]}, Torvik {info['torvik_scores'][g][0]}-{info['torvik_scores'][g][1]}" for g in info["differ"][:20]))
    md.append(f"- Predicted games already played with no final score: {len(unscored)}." + (" " + ", ".join(unscored[:12]) if unscored else ""))
    if info.get("reversed_open"):
        md.append(f"- Opening spreads left out because they look reversed against the closing line: {len(info['reversed_open'])}. " + ", ".join(info["reversed_open"][:12]))
    md.append(f"- Bets still waiting on a past game: {len(late)}. Bets on games from today on: {len(waiting)}. Cancelled games: {len(info['void'])}.")
    return "\n".join(md) + "\n"


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "capture"):
        capture()
    if mode in ("all", "judge"):
        judge()
