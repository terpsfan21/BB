"""Collect and match public player-availability statuses; no ratings adjustments."""
import datetime as dt
import json
import os
from pathlib import Path
import urllib.request

if __package__:
    from .ingest_4codds import norm
else:
    from ingest_4codds import norm

URL = "https://api.prop-line.com/v1/sports/basketball_ncaab/injuries"
FILENAME = "injuries_latest.json"
FIELDS = ("player_name", "player_id", "espn_athlete_id", "team", "team_abbr", "espn_team_id",
          "status", "status_code", "status_since", "source_updated_at", "expected_return", "source")


def identity(row):
    player = row.get("player_id") or row.get("espn_athlete_id") or row["player_name"]
    return (row["team"], str(player), row["source"])


def read_snapshot(directory):
    path = Path(directory) / FILENAME
    if path.is_file():
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)
    return None


def normalize_snapshot(report, previous, captured):
    if not isinstance(report, dict) or not isinstance(report.get("players"), list):
        raise ValueError("Unexpected PropLine injuries response")
    old = {identity(row): row for row in (previous or {}).get("players", [])}
    players = {}
    for raw in report["players"]:
        if not isinstance(raw, dict) or not raw.get("team") or not raw.get("player_name") or not raw.get("status"):
            continue
        row = {field: raw.get(field) for field in FIELDS}
        row["source"] = row["source"] or "espn"
        key = identity(row)
        prior = old.get(key)
        if prior:
            if (prior["status_code"] or prior["status"]) != (row["status_code"] or row["status"]):
                row["observed_change_at"] = captured
            elif prior.get("observed_change_at"):
                row["observed_change_at"] = prior["observed_change_at"]
        if key not in players or str(row["source_updated_at"] or "") >= str(players[key]["source_updated_at"] or ""):
            players[key] = row
    if report["players"] and not players:
        raise ValueError("No recognized players in a nonempty injury report")
    return {"captured_utc": captured, "players": list(players.values())}


def fetch_availability(directory, *, audit=None):
    request = urllib.request.Request(URL, headers={
        "User-Agent": "cbb-hub-collector", "Accept": "application/json",
        "X-API-Key": os.environ["PROPLINE_API_KEY"],
    })
    if audit is not None:
        audit.requesting(45)
    with urllib.request.urlopen(request, timeout=45) as response:
        data = json.load(response) if audit is None else audit.decode(response)
        quota = response.headers
    captured = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    snapshot = normalize_snapshot(data, read_snapshot(directory), captured)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / FILENAME
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(path)
    return len(snapshot["players"]), quota


def attach_team_reports(snapshot, teams, id_map=None, aliases=None):
    """Resolve exact names/IDs first, then unambiguous school prefixes for team nicknames."""
    id_map = id_map or {}
    names = {}
    for team in teams:
        names.setdefault(norm(team), set()).add(team)
    espn_names = {}
    for label, matches in (aliases or {}).items():
        espn_names.setdefault(norm(label), set()).update(matches)
    by_team = {}
    for row in snapshot["players"]:
        source_name = norm(row["team"])
        team = id_map.get(str(row.get("espn_team_id") or ""))
        matches = names.get(source_name) or espn_names.get(source_name) or espn_names.get(norm(row.get("team_abbr") or ""), set())
        if not matches:
            prefixes = [prefix for prefix in names if source_name.startswith(prefix + " ")]
            if prefixes:
                # A different known school within the same prefix can make a short-name match ambiguous.
                prefix = max(prefixes, key=len)
                matches = names[prefix]
                if any(other.startswith(prefix + " ") and other not in prefixes for other in names):
                    matches = set()
        if team is None and len(matches) == 1:
            team = next(iter(matches))
        if team is not None:
            by_team.setdefault(team, []).append(row)
    return {"captured_utc": snapshot["captured_utc"], "by_team": by_team}
