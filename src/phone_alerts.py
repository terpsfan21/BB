"""Print phone-alert lines for new FanDuel +EV flags and new daily parlay candidates.

Reads the private logs the hub export writes and remembers what it has already
printed in a private state file, so each flag and each parlay is announced once.
Only games that have not tipped are announced. Each line is under 200 characters.

    python3 src/phone_alerts.py            print new alerts and mark them as sent
    python3 src/phone_alerts.py --dry-run  print without marking
"""
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_LOG = ROOT / "data/raw/leans/fd_ev_flags.csv"
PARLAY_LOG = ROOT / "data/raw/parlay/daily_parlay_log.csv"
STATE = ROOT / "data/raw/leans/phone_alerts_sent.json"
LIMIT = 195
MAX_AGE_MINUTES = 90


def _rows(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _price(value):
    number = int(round(float(value)))
    return f"+{number}" if number > 0 else str(number)


def _minutes(then, now):
    a = datetime.strptime(then, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    b = datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return int((b - a).total_seconds() // 60)


def ev_text(row):
    if row["market"] == "moneyline":
        pick = f"{row['side']} ML"
    elif row["market"] == "total":
        pick = f"{row['side']} {float(row['line']):g} ({row['away']}/{row['home']})"
    else:
        pick = f"{row['side']} {float(row['line']):+g}"
    return f"{pick} {_price(row['fd_price'])} +{float(row['ev']) * 100:.1f}%"


def ev_alerts(rows, sent, now):
    """One combined line for every unsent flag whose game has not tipped."""
    fresh = [r for r in rows if r["tip_utc"] > now and "|".join((r["gid"], r["market"], r["side"])) not in sent]
    keys = ["|".join((r["gid"], r["market"], r["side"])) for r in fresh]
    fresh = [r for r in fresh if _minutes(r["logged_utc"], now) <= MAX_AGE_MINUTES]  # older ones are marked, not sent
    if not fresh:
        return [], keys
    fresh.sort(key=lambda r: -float(r["ev"]))
    oldest = max(_minutes(r["logged_utc"], now) for r in fresh)
    head, tail = "FD +EV: ", f" (seen up to {oldest}m ago, recheck price)"
    parts, more = [], 0
    for r in fresh:
        text = ev_text(r)
        if len(head + "; ".join(parts + [text]) + tail) + 12 > LIMIT:
            more += 1
        else:
            parts.append(text)
    line = head + "; ".join(parts) + (f"; +{more} more" if more else "") + tail
    return [line], keys


def parlay_alerts(rows, sent, now):
    """The latest candidate per date, announced once per book and set of legs, before its first tip."""
    latest = {}
    for r in rows:
        latest[r["date"]] = r
    lines, keys = [], []
    for r in latest.values():
        legs = json.loads(r["legs"])
        key = "parlay|" + r["date"] + "|" + r["book"] + "|" + ",".join(sorted(x["gid"] + x["team"] for x in legs))
        if key in sent or min(x["tip_utc"] for x in legs) <= now:
            continue
        picks = " + ".join(f"{x['team']} {_price(x['american'])}" for x in legs)
        line = f"Parlay {r['book']} {_price(r['american'])}: {picks}. Model {float(r['probability']) * 100:.0f}%, EV +{float(r['ev']) * 100:.0f}%"
        lines.append(line[:LIMIT])
        keys.append(key)
    return lines, keys


def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sent = set(json.loads(STATE.read_text()) if STATE.exists() else [])
    lines, keys = [], []
    # FanDuel +EV alerts were switched off on 2026-12-16 at the owner's request.  Flags are still marked as seen,
    # so turning the alerts back on later will not send a backlog.
    keys += ev_alerts(_rows(EV_LOG), sent, now)[1]
    # Daily parlay alerts were switched off the same day, also at the owner's request, and are marked as seen too.
    keys += parlay_alerts(_rows(PARLAY_LOG), sent, now)[1]
    for line in lines:
        print("ALERT: " + line)
    if not lines:
        print("no new alerts")
    if keys and "--dry-run" not in sys.argv:
        STATE.write_text(json.dumps(sorted(sent | set(keys))))


if __name__ == "__main__":
    main()
