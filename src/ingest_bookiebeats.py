"""Convert owner-provided Bookie Beats exports to a private CBB Hub alerts CSV.

    python3 src/ingest_bookiebeats.py archive.zip --from-date 2026-11-01
    python3 src/ingest_bookiebeats.py channel.json --output data/raw/bookiebeats/alerts.csv
"""
import argparse
from collections import Counter
import csv
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
from zipfile import ZipFile
from zoneinfo import ZoneInfo

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data/raw/bookiebeats/alerts.csv"
FIELDS = ["alert_id", "ping_utc", "game_date", "away", "home", "book", "side", "line", "price", "reconstructed"]
LEAGUE = re.compile(r"Basketball\s*\|\s*NCAAB(?:-[A-Z0-9]+)?", re.I)
BOOKS = {"fanduel": "FanDuel", "caesars": "Caesars", "betmgm": "BetMGM"}
PRICE = re.compile(r"^:?(fanduel|caesars|betmgm):?\s*([+-]?\d{3,}|even)\b", re.I)
SELECTION = re.compile(r"(over|under)\s+(\d+(?:\.\d+)?)", re.I)
ARCHIVE_CHANNEL = re.compile(r"Basketball[^/]*/[^/]* - (?:FanDuel|Caesars|BetMGM) \[", re.I)
EASTERN = ZoneInfo("America/New_York")


def read_channels(path):
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith(".json") and not name.startswith("__MACOSX/") and ARCHIVE_CHANNEL.search(name):
                    with archive.open(name) as stream:
                        yield json.load(stream)
    else:
        with path.open(encoding="utf-8-sig") as stream:
            yield json.load(stream)


def game_date(text, ping):
    match = re.match(r"(\d{1,2})-(\d{1,2})[,\s]", text)
    if not match:
        raise ValueError("missing game date")
    month, day = map(int, match.groups())
    local_day = ping.astimezone(EASTERN).date()
    candidates = []
    for year in range(local_day.year - 1, local_day.year + 2):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    return min(candidates, key=lambda candidate: abs(candidate - local_day))


def collect(paths, from_date=None):
    rows, counts = {}, Counter()
    for path in paths:
        for channel in read_channels(path):
            counts["channels"] += 1
            for message in channel["messages"]:
                for index, embed in enumerate(message.get("embeds") or []):
                    lines = [line.strip() for line in embed.get("description", "").splitlines() if line.strip()]
                    if len(lines) < 4 or not LEAGUE.fullmatch(lines[1]) or lines[3].lower() != "total points":
                        continue
                    counts["ncaab_totals"] += 1
                    try:
                        field = embed["fields"][0]
                        quote = PRICE.match(field["value"].strip())
                        selection = SELECTION.fullmatch(field["name"].replace("**", "").strip())
                        teams = re.split(r"\s+(?:vs\.?|@|at)\s+", lines[0], flags=re.I)
                        ping = datetime.fromisoformat(message["timestamp"])
                        event_day = game_date(lines[2], ping)
                        if not quote or not selection or len(teams) != 2 or ping.utcoffset() is None:
                            raise ValueError("invalid alert fields")
                        posted_price = 100 if quote[2].lower() == "even" else int(quote[2])
                        if abs(posted_price) < 100:
                            raise ValueError("invalid American odds")
                        ident = f"{message['id']}:{index}"
                    except (IndexError, KeyError, TypeError, ValueError):
                        counts["unparsed"] += 1
                        continue
                    if from_date and event_day < from_date:
                        counts["before_cutoff"] += 1
                        continue
                    if ident in rows:
                        counts["duplicate"] += 1
                        continue
                    rows[ident] = dict(alert_id=ident, ping_utc=ping.astimezone(timezone.utc).isoformat(
                        timespec="milliseconds").replace("+00:00", "Z"), game_date=event_day.isoformat(),
                        away=teams[0], home=teams[1], book=BOOKS[quote[1].lower()], side=selection[1].title(), line=selection[2],
                        price=posted_price, reconstructed="false")
    return sorted(rows.values(), key=lambda row: (row["ping_utc"], row["alert_id"])), counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", nargs="+", type=Path)
    parser.add_argument("--from-date", type=date.fromisoformat)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    rows, counts = collect(args.exports, args.from_date)
    if not rows:
        parser.exit(1, f"No matching alerts. {dict(counts)}\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} NCAAB totals alerts. {dict(Counter(row['book'] for row in rows))}. {dict(counts)}")


if __name__ == "__main__":
    main()
