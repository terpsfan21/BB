"""Coverage and integrity of the PropLine archive, one row per UTC day. Reads clocks and terms only, no results."""
import csv
import datetime as dt
import gzip
from collections import Counter, defaultdict
from pathlib import Path

from .journal import OPS, ROOT

RAW = OPS.parent / "propline"


def main():
    polls = defaultdict(list)
    for s in (RAW / "quote_polls.txt").read_text().split():
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        polls[t.date().isoformat()].append(t)
    rows = []
    for path in sorted((RAW / "daily").glob("*.csv.gz")):
        day = path.name[:10]
        c = Counter()
        stamps = set()
        with gzip.open(path, "rt") as f:
            for r in csv.DictReader(f):
                c["quotes"] += 1
                stamps.add(r["obs_ts_utc"])
                try:
                    p, o, u = float(r["point"]), float(r["price1"]), float(r["price2"])
                    c["bad_price"] += min(abs(o), abs(u)) < 100
                    c["total_out_of_range"] += r["market"] == "total" and not 90 <= p <= 220
                except ValueError:
                    c["unreadable"] += 1
                if r["book_ts_utc"]:
                    age = (dt.datetime.fromisoformat(r["obs_ts_utc"].replace("Z", "+00:00")) - dt.datetime.fromisoformat(r["book_ts_utc"].replace("Z", "+00:00"))).total_seconds()
                    c["older_than_180s"] += age > 180
        t = sorted(polls.get(day, []))
        gaps = [(b - a).total_seconds() / 60 for a, b in zip(t, t[1:])]
        slots = len({int(x.timestamp()) // 120 for x in t})
        rows.append(dict(day_utc=day, polls=len(t), two_minute_slots_with_a_poll=slots, share_of_720=round(slots / 720, 3), longest_gap_minutes=round(max(gaps), 1) if gaps else "",
                         first_poll=t[0].strftime("%H:%M") if t else "", last_poll=t[-1].strftime("%H:%M") if t else "", quotes=c["quotes"], unreadable=c["unreadable"], bad_price=c["bad_price"],
                         total_out_of_range=c["total_out_of_range"], older_than_180s_share=round(c["older_than_180s"] / c["quotes"], 4) if c["quotes"] else ""))
    out = ROOT / "research_v5/ops/archive_quality.csv"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    print(out.read_text())


if __name__ == "__main__":
    main()
