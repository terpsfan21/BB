"""Was every expected prediction run made, on fresh inputs, for every game?  Reads the append-only logs only.

Freshness rule: a run on Eastern date D should use ratings dated D-1 (what the models were trained on).
  FRESH           snapshot dated D-1
  STALE_1_DAY     D-2
  STALE           older than that
A stale run is still logged and scored, but its rows carry the label everywhere they are used."""
from pathlib import Path

import pandas as pd

ET = "America/New_York"
MORNING_DEADLINE_UTC = 14           # the morning run is due at 10:23 UTC; alert when nothing is logged by 14:00
FIRST_RUN = "2026-11-19"


def freshness(run_ts, snapshot):
    if not isinstance(snapshot, str) or not snapshot:
        return "NO_SNAPSHOT", None
    day = pd.Timestamp(run_ts).tz_convert(ET).normalize().tz_localize(None) if pd.Timestamp(run_ts).tzinfo else pd.Timestamp(run_ts).normalize()
    lag = (day - pd.Timestamp(snapshot)).days
    return ("FRESH" if lag <= 1 else "STALE_1_DAY" if lag == 2 else "STALE"), lag


def label(rows):
    """Adds freshness and snapshot_lag_days to prediction rows."""
    pairs = {k: freshness(*k) for k in set(zip(rows.run_ts_utc, rows.ratings_snapshot))}
    got = [pairs[k] for k in zip(rows.run_ts_utc, rows.ratings_snapshot)]
    return rows.assign(data_freshness=[g[0] for g in got], snapshot_lag_days=[g[1] for g in got])


def daily(totals, spreads, finals=None, bets=None, quote_status=None, through=None, spread_start="2026-12-09"):
    """One row per Eastern date from the first run to `through`.
    totals, spreads: the append-only prediction logs (strings).  finals: gid -> score.  bets: independent spread and totals
    bet rows (original record).  quote_status: frame [date, status] of judged quotes."""
    t, s = totals[totals.kind == "prospective"].copy(), spreads[spreads.kind == "prospective"].copy()
    for d in (t, s):
        d["run_day"] = pd.to_datetime(d.run_ts_utc, utc=True).dt.tz_convert(ET).dt.date.astype(str)
    t = label(t)
    through = through or t.run_day.max()
    rows = []
    for day in pd.date_range(FIRST_RUN, through).strftime("%Y-%m-%d"):
        run, srun = t[t.run_day == day], s[s.run_day == day]
        games = t[t.game_date == day].drop_duplicates("muid")
        fresh = games.muid.isin(run.muid)
        sgames = s[(s.game_date == day)].drop_duplicates("muid")
        r = {"date": day, "prediction_run": "OK" if len(run) else "MISSING", "runs": int(run.run_ts_utc.nunique()),
             "first_run_utc": run.run_ts_utc.min() if len(run) else None, "ratings_snapshot": run.ratings_snapshot.min() if len(run) else None,
             "freshness": max(run.data_freshness, key=lambda x: ["FRESH", "STALE_1_DAY", "STALE", "NO_SNAPSHOT"].index(x)) if len(run) else None,
             "snapshot_lag_days": int(run.snapshot_lag_days.max()) if len(run) else None,
             "known_games_that_day": len(games), "scored_that_day": int(fresh.sum()), "not_rescored_that_day": int((~fresh).sum()),
             "rows_logged": len(run), "spread_rows_logged": len(srun) if day >= spread_start else None,
             "feature_failures": None}
        if finals is not None:
            played = [g for g, d in finals.items() if d["date"] == day]
            r["finished_games"] = len(played)
            r["finished_games_never_predicted"] = len(set(played) - set(t.muid))
            r["unresolved_settlements"] = int((~games.muid.isin(finals)).sum()) if day < through else None
        if bets is not None:
            b = bets[bets.game_date == day]
            r["qualified_bets"] = len(b)
            r["bets_without_a_quote"] = int((b.entry_basis == "NO_QUOTE").sum())
        if quote_status is not None:
            q = quote_status[quote_status.date == day]
            r["quarantined_quotes"], r["invalid_quotes"] = int(q[q.status == "QUARANTINED"].n.sum()), int(q[q.status == "INVALID"].n.sum())
        if day >= spread_start and len(run):                       # the two logs are written together: a gap means a failed calculation
            r["feature_failures"] = len(set(run.muid) - set(srun.muid)) if day > spread_start else None
        rows.append(r)
    return pd.DataFrame(rows)


def alerts(totals, now, collector_last_poll=None):
    """Problems that need a person today.  Safe to run every hour."""
    now = pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    t = totals[totals.kind == "prospective"]
    out = []
    last = pd.Timestamp(t.run_ts_utc.max())
    today = now.tz_convert(ET).date()
    if last.tz_convert(ET).date() < today and now.hour >= MORNING_DEADLINE_UTC:
        out.append({"level": "ERROR", "code": "MISSING_PREDICTION_RUN", "message": f"No predictions logged on {today}. Last run {t.run_ts_utc.max()}."})
    if (now - last) > pd.Timedelta(hours=36):
        out.append({"level": "ERROR", "code": "PREDICTIONS_STOPPED", "message": f"{(now - last).total_seconds() / 3600:.0f} hours since the last prediction run."})
    r = t[t.run_ts_utc == t.run_ts_utc.max()]
    state, lag = freshness(r.run_ts_utc.iloc[0], r.ratings_snapshot.min())
    if state != "FRESH":
        out.append({"level": "ERROR" if state == "STALE" else "WARN", "code": "STALE_RATINGS", "message": f"The last run used ratings dated {r.ratings_snapshot.min()}, {lag} days before the run."})
    if collector_last_poll is not None:
        gap = (now - pd.Timestamp(collector_last_poll)).total_seconds() / 60
        if gap > 30:
            out.append({"level": "WARN", "code": "ODDS_COLLECTOR_GAP", "message": f"{gap:.0f} minutes since the last odds poll."})
    return out


def main(argv=None):
    """python3 src/integrity/health.py [--strict]: prints today's alerts.  --strict exits 1 the first time an ERROR is seen on
    an Eastern date (from 10 AM, after the morning retries), so a problem sends one notice a day.  Seen alerts are kept in
    data/forward/alert_log.csv."""
    import sys
    argv = sys.argv[1:] if argv is None else argv
    root = Path(__file__).resolve().parents[2]
    t = pd.read_csv(root / "data/forward/predictions.csv", dtype=str)
    found = alerts(t, pd.Timestamp.now(tz="UTC"))
    for a in found:
        print(f"::{'error' if a['level'] == 'ERROR' else 'warning'}::{a['code']}: {a['message']}")
    print(f"health: {len(found)} alert(s)")
    now = pd.Timestamp.now(tz="UTC")
    log = root / "data/forward/alert_log.csv"
    return 1 if "--strict" in argv and first_today(found, now, log) else 0


def first_today(found, now, log):
    """Log each ERROR once per Eastern date; -> the ones not logged before today."""
    et = now.tz_convert(ET)
    if et.hour < 10:
        return []
    old = pd.read_csv(log, dtype=str) if log.exists() else pd.DataFrame(columns=["date", "first_seen_utc", "code", "message"])
    seen = set(old[old.date == str(et.date())].code)
    new = [a for a in found if a["level"] == "ERROR" and a["code"] not in seen]
    if new:
        rows = pd.DataFrame([{"date": str(et.date()), "first_seen_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "code": a["code"], "message": a["message"]} for a in new])
        rows.to_csv(log, mode="a", header=not log.exists(), index=False)
    return new


if __name__ == "__main__":
    raise SystemExit(main())
