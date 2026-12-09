"""Display-only availability scenarios: who plays how much, and what that does to a spread and total.

Everything here is built from Torvik's public player files and the saved availability snapshot.
Nothing feeds a rating, the frozen model, or a logged prediction.  The scenarios are written to
their own log before tip so they can be tested against the unadjusted baseline later.

How a scenario is priced
  1. Normal workload.  For each player, 60% of the mean of his last five appearances plus 40% of the
     mean of all appearances.  A player who has not appeared in the team's last three games and is not
     on the availability report is treated as out of the rotation (his recent minutes, zeros included).
  2. Rotations always total 200 regulation player-minutes.  A missing player's minutes go to teammates
     in proportion to their own workload and positional similarity, blended with who actually gained
     minutes in games he missed this season when there are at least two of those.  Nobody passes 38.
  3. Reference rotation.  The team projection was fitted to the games already played, so the reference
     is each player's average minutes over all team games, missed games counted as zero.  A player who
     has been out for three weeks is mostly out of the reference already and is not deducted twice.
  4. Impact.  Offensive BPM moves the team's scoring, defensive BPM moves the opponent's scoring, both
     per 100 possessions: sum of BPM x (scenario minutes - reference minutes) / 40.  BPM is shrunk toward
     a below-average prior for players with few minutes.  Points = per-100 change x game tempo / 100.
"""
import csv
import datetime as dt
import difflib
import gzip
import io
import json
import math
import os
import re
import urllib.request
from pathlib import Path

import pandas as pd

GAMES_URL = "https://barttorvik.com/{season}_all_advgames.json.gz"
SEASON_URL = "https://barttorvik.com/getadvstats.php?year={season}&csv=1"
CACHE_HOURS = 6
REGULATION = 200.0
MAX_MINUTES = 38.0
RECENT_GAMES = 5
RECENT_WEIGHT = 0.6
DROPPED_AFTER = 3            # team games without an appearance before an unreported player leaves the rotation
SHRINK_MINUTES = 120.0       # season minutes at which a player's own BPM and the prior weigh the same
PRIOR_OBPM, PRIOR_DBPM = -1.5, -0.5
MIN_MISSED_GAMES = 2         # games missed (and played) before observed replacement minutes are used
DEFAULT_TEMPO = 68.0
# Torvik game-log columns used here (index in each row of the all_advgames file)
G_DATE, G_MUID, G_MIN, G_OBPM, G_DBPM, G_TEAM, G_PLAYER, G_PID = 0, 6, 8, 30, 31, 47, 48, 51
# Torvik season-file columns: name, team, role
S_NAME, S_TEAM, S_PID, S_ROLE = 0, 1, 32, 64
POSITION = {"Pure PG": 1.0, "Scoring PG": 1.2, "Combo G": 1.6, "Wing G": 2.4, "Wing F": 3.2,
            "Stretch 4": 4.0, "PF/C": 4.5, "C": 5.0}
LOG_COLUMNS = ["logged_utc", "gid", "date", "tip_utc", "away", "home", "scenario", "availability_captured_utc",
               "player_data_through", "baseline_spread", "baseline_total", "adjusted_spread", "adjusted_total",
               "spread_change", "total_change", "away_points_change", "home_points_change",
               "away_out", "home_out", "away_minutes", "home_minutes", "away_replacements", "home_replacements"]
UA = {"User-Agent": "Mozilla/5.0"}


def utc_now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_name(name):
    name = re.sub(r"[.,'’`-]", " ", str(name).lower())
    return " ".join(w for w in name.split() if w not in {"jr", "sr", "ii", "iii", "iv", "v"})


# ----------------------------------------------------------------------------- Torvik player files
def load_player_data(directory, season, max_age_hours=CACHE_HOURS, fetch=True):
    """Game logs and roles, cached on disk.  A failed download keeps the last good copy."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    files = {"games": (directory / f"{season}_all_advgames.json.gz", GAMES_URL.format(season=season)),
             "season": (directory / f"{season}_advstats.csv", SEASON_URL.format(season=season))}
    for path, url in files.values():
        old = not path.exists() or (dt.datetime.now().timestamp() - path.stat().st_mtime) > max_age_hours * 3600
        if fetch and old:
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as response:
                    body = response.read()
                if body[:1] == b"<" or len(body) < 10_000:
                    raise ValueError("not a data file")
                tmp = path.with_suffix(path.suffix + ".tmp")
                tmp.write_bytes(body)
                tmp.replace(path)
            except Exception as error:                 # keep the last good copy
                print(f"player data: {path.name} not refreshed ({str(error)[:80]})")
    games_path, season_path = files["games"][0], files["season"][0]
    if not games_path.exists():
        return None
    with gzip.open(games_path, "rt", encoding="utf-8") as stream:
        raw = json.load(stream)
    logs = pd.DataFrame({"date": [r[G_DATE] for r in raw], "muid": [r[G_MUID] for r in raw],
                         "minutes": [float(r[G_MIN] or 0) for r in raw], "obpm": [float(r[G_OBPM] or 0) for r in raw],
                         "dbpm": [float(r[G_DBPM] or 0) for r in raw], "team": [r[G_TEAM] for r in raw],
                         "player": [r[G_PLAYER] for r in raw], "pid": [str(r[G_PID]) for r in raw]})
    logs["date"] = pd.to_datetime(logs.date, format="%Y%m%d").dt.strftime("%Y-%m-%d")
    roles = {}
    if season_path.exists():
        with open(season_path, encoding="utf-8", newline="") as stream:
            for row in csv.reader(stream):
                if len(row) > S_ROLE:
                    roles[str(row[S_PID])] = row[S_ROLE]
    stamp = dt.datetime.fromtimestamp(games_path.stat().st_mtime, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"logs": logs, "roles": roles, "fetched_utc": stamp}


# ----------------------------------------------------------------------------- rotations
def team_rotation(logs, roles, team, before, reported=()):
    """One row per player from games played before `before` (YYYY-MM-DD): workloads and shrunk BPM."""
    t = logs[(logs.team == team) & (logs.date < before)]
    if t.empty:
        return None
    games = t.groupby("muid").date.first().sort_values()
    order = list(games.index)                                   # team games, oldest first
    minutes = t.pivot_table(index="pid", columns="muid", values="minutes", aggfunc="sum").reindex(columns=order).fillna(0.0)
    names = t.groupby("pid").player.last()
    reported = {clean_name(n) for n in reported}
    rows = []
    for pid, played in minutes.iterrows():
        appearances = played[played > 0]
        if appearances.empty:
            continue
        normal = RECENT_WEIGHT * appearances.tail(RECENT_GAMES).mean() + (1 - RECENT_WEIGHT) * appearances.mean()
        idle = int((played.iloc[::-1] > 0).values.argmax())      # team games since the last appearance
        if idle >= DROPPED_AFTER and clean_name(names[pid]) not in reported:
            normal = played.tail(RECENT_GAMES).mean()            # out of the rotation without a report
        own = t[t.pid == pid]
        total = own.minutes.sum()
        weight = total / (total + SHRINK_MINUTES)
        obpm = (own.obpm * own.minutes).sum() / total if total else PRIOR_OBPM
        dbpm = (own.dbpm * own.minutes).sum() / total if total else PRIOR_DBPM
        rows.append({"pid": pid, "player": names[pid], "role": roles.get(pid, ""),
                     "games": int((played > 0).sum()), "team_games": len(order), "season_minutes": round(total, 1),
                     "last_played": games[appearances.index[-1]], "idle_games": idle,
                     "normal": normal, "reference": played.mean(),
                     "obpm": weight * obpm + (1 - weight) * PRIOR_OBPM, "dbpm": weight * dbpm + (1 - weight) * PRIOR_DBPM})
    rot = pd.DataFrame(rows).set_index("pid")
    rot["reference"] *= REGULATION / rot.reference.sum()
    rot["normal"] *= REGULATION / rot.normal.sum()             # full-strength rotation
    rot.attrs["minutes"] = minutes
    rot.attrs["through"] = games.iloc[-1]
    return rot


def match_players(rotation, names):
    """Map reported names to player ids on this team; unmatched names map to None."""
    known = {clean_name(row.player): pid for pid, row in rotation.iterrows()}
    out = {}
    for name in names:
        key = clean_name(name)
        if key in known:
            out[name] = known[key]
            continue
        close = difflib.get_close_matches(key, list(known), n=1, cutoff=0.82)
        out[name] = known[close[0]] if close else None
    return out


def _similarity(role_a, role_b):
    return math.exp(-abs(POSITION.get(role_a, 3.0) - POSITION.get(role_b, 3.0)))


def scenario_minutes(rotation, out):
    """Minutes with the players in `out` (ids) unavailable.  Returns (minutes by id, replacement gains)."""
    out = [pid for pid in out if pid in rotation.index]
    minutes = rotation.normal.copy()
    available = [pid for pid in rotation.index if pid not in out]
    gains = pd.Series(0.0, index=rotation.index)
    history = rotation.attrs.get("minutes")
    for pid in out:
        missing = minutes[pid]
        minutes[pid] = 0.0
        if missing <= 0 or not available:
            continue
        weights = pd.Series({a: rotation.normal[a] * _similarity(rotation.role[a], rotation.role[pid]) for a in available})
        weights = weights / weights.sum() if weights.sum() > 0 else pd.Series(1 / len(available), index=available)
        if history is not None and pid in history.index:
            played = history.loc[pid] > 0
            first = played.values.argmax()                       # only count games after he first appeared
            missed = ~played & (pd.RangeIndex(len(played)) >= first)
            if missed.sum() >= MIN_MISSED_GAMES and played.sum() >= MIN_MISSED_GAMES:
                seen = (history.loc[available, missed.values].mean(axis=1)
                        - history.loc[available, played.values].mean(axis=1)).clip(lower=0)
                if seen.sum() > 0:
                    weights = 0.5 * weights + 0.5 * seen / seen.sum()
        gains = gains.add(missing * weights, fill_value=0.0)
    minutes = minutes.add(gains, fill_value=0.0)
    for _ in range(20):                                          # cap workloads, hand the excess to the rest
        over = minutes > MAX_MINUTES
        excess = (minutes[over] - MAX_MINUTES).sum()
        if excess <= 1e-9:
            break
        minutes[over] = MAX_MINUTES
        room = [a for a in available if minutes[a] < MAX_MINUTES and minutes[a] > 0]
        if not room:
            break
        share = minutes[room] / minutes[room].sum()
        minutes[room] += excess * share
        gains[room] += excess * share
    if minutes.sum() > 0:
        minutes *= REGULATION / minutes.sum()
    return minutes, gains[gains > 0.05].sort_values(ascending=False)


def team_change(rotation, minutes):
    """(offence, defence) change per 100 possessions against the reference rotation; + is better."""
    delta = (minutes - rotation.reference) / 40.0
    return float((rotation.obpm * delta).sum()), float((rotation.dbpm * delta).sum())


# ----------------------------------------------------------------------------- game scenarios
def _team_block(rotation, report, date):
    names = [p["player_name"] for p in report]
    ids = match_players(rotation, names) if rotation is not None else {n: None for n in names}
    players = []
    for p in report:
        pid = ids[p["player_name"]]
        row = rotation.loc[pid] if pid is not None else None
        players.append({"name": p["player_name"], "status": p["status"],
                        "code": (p.get("status_code") or p["status"] or "").lower(), "pid": pid,
                        "matched": pid is not None,
                        "games": None if row is None else int(row.games),
                        "team_games": None if row is None else int(row.team_games),
                        "last_played": None if row is None else row.last_played})
    return players


def game_scenarios(game, availability, data, now=None):
    """Baseline and availability scenarios for one slate game, or None when no listed player is involved."""
    reports = {side: availability["by_team"].get(game[side], []) for side in ("away", "home")}
    if not any(reports.values()) or game.get("t_spread") is None or game.get("t_total") is None:
        return None
    tempo = game.get("t_tempo") or DEFAULT_TEMPO
    teams, blocks = {}, {}
    for side in ("away", "home"):
        names = [p["player_name"] for p in reports[side]]
        teams[side] = team_rotation(data["logs"], data["roles"], game[side], game["date"], names)
        blocks[side] = _team_block(teams[side], reports[side], game["date"])
    if all(rotation is None for rotation in teams.values()):
        return None
    uncertain = any(p["code"] != "out" and p["matched"] for side in blocks for p in blocks[side])
    plans = [("all_available", "Everyone listed plays", lambda p: False),
             ("reported_out", "Players ruled out sit" + ("; questionable play" if uncertain else ""), lambda p: p["code"] == "out")]
    if uncertain:
        plans.append(("questionable_sit", "Ruled out and questionable all sit", lambda p: True))
    scenarios = []
    for key, label, sits in plans:
        change, detail = {}, {}
        for side in ("away", "home"):
            rotation = teams[side]
            if rotation is None:
                change[side] = (0.0, 0.0)
                detail[side] = {"out": [], "minutes": {}, "replacements": {}}
                continue
            out = [p["pid"] for p in blocks[side] if p["matched"] and sits(p)]
            minutes, gains = scenario_minutes(rotation, out)
            change[side] = team_change(rotation, minutes)
            detail[side] = {"out": [rotation.player[pid] for pid in out],
                            "minutes": {pid: round(float(m), 1) for pid, m in minutes.items()},
                            "replacements": {rotation.player[pid]: round(float(m), 1) for pid, m in gains.head(5).items()}}
        scale = tempo / 100.0
        home_points = (change["home"][0] - change["away"][1]) * scale     # own offence up, opponent's defence up
        away_points = (change["away"][0] - change["home"][1]) * scale
        spread_change, total_change = -(home_points - away_points), home_points + away_points
        scenarios.append({"key": key, "label": label,
                          "spread": round(game["t_spread"] + spread_change, 1), "total": round(game["t_total"] + total_change, 1),
                          "spread_change": round(spread_change, 2), "total_change": round(total_change, 2),
                          "away_points_change": round(away_points, 2), "home_points_change": round(home_points, 2),
                          "teams": detail})
    rosters = {}
    for side in ("away", "home"):
        rotation = teams[side]
        if rotation is None:
            rosters[side] = []
            continue
        status = {p["pid"]: p["status"] for p in blocks[side] if p["matched"]}
        keep = rotation[(rotation.normal >= 3) | (rotation.reference >= 3) | rotation.index.isin(list(status))]
        rosters[side] = [{"pid": pid, "name": row.player, "role": row.role, "status": status.get(pid),
                          "games": int(row.games), "team_games": int(row.team_games), "last_played": row.last_played,
                          "reference": round(float(row.reference), 1), "obpm": round(float(row.obpm), 1), "dbpm": round(float(row.dbpm), 1)}
                         for pid, row in keep.sort_values("normal", ascending=False).iterrows()]
    through = max(rotation.attrs["through"] for rotation in teams.values() if rotation is not None)
    return {"gid": game["gid"], "baseline": {"spread": game["t_spread"], "total": game["t_total"], "tempo": tempo},
            "availability_captured_utc": availability["captured_utc"], "player_data_through": through,
            "player_data_fetched_utc": data["fetched_utc"],
            "unmatched": {side: [p["name"] for p in blocks[side] if not p["matched"]] for side in ("away", "home")},
            "rosters": rosters, "scenarios": scenarios}


def build_player_impact(slate, availability, data, now):
    """Scenarios for every slate game with a listed player.  `now` is an ISO UTC string."""
    if not availability or not data:
        return {}
    out = {}
    for game in slate:
        if game["away"] in availability["by_team"] or game["home"] in availability["by_team"]:
            try:
                result = game_scenarios(game, availability, data, now)
            except Exception as error:                 # one bad roster must not stop the hub refresh
                print(f"player impact: {game['gid']} skipped ({type(error).__name__}: {str(error)[:80]})")
                result = None
            if result:
                out[game["gid"]] = result
    return out


def log_scenarios(path, slate, impact, now):
    """Append each pre-tip scenario whose numbers or inputs changed since it was last logged."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    last = {}
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                last[(row["gid"], row["scenario"])] = row
    games = {g["gid"]: g for g in slate}
    rows = []
    for gid, result in impact.items():
        game = games[gid]
        if not game.get("tip_utc") or game["tip_utc"] <= now:
            continue                                   # never log at or after tip
        names = {side: {p["pid"]: p["name"] for p in result["rosters"][side]} for side in ("away", "home")}
        for s in result["scenarios"]:
            row = {"logged_utc": now, "gid": gid, "date": game["date"], "tip_utc": game["tip_utc"],
                   "away": game["away"], "home": game["home"], "scenario": s["key"],
                   "availability_captured_utc": result["availability_captured_utc"],
                   "player_data_through": result["player_data_through"],
                   "baseline_spread": result["baseline"]["spread"], "baseline_total": result["baseline"]["total"],
                   "adjusted_spread": s["spread"], "adjusted_total": s["total"],
                   "spread_change": s["spread_change"], "total_change": s["total_change"],
                   "away_points_change": s["away_points_change"], "home_points_change": s["home_points_change"]}
            for side in ("away", "home"):
                team = s["teams"][side]
                row[f"{side}_out"] = json.dumps(team["out"])
                row[f"{side}_minutes"] = json.dumps({names[side].get(pid, pid): m for pid, m in team["minutes"].items() if m >= 0.5})
                row[f"{side}_replacements"] = json.dumps(team["replacements"])
            before = last.get((gid, s["key"]))
            same = before and all(str(row[c]) == before[c] for c in LOG_COLUMNS
                                  if c not in {"logged_utc", "availability_captured_utc"})
            if not same:
                rows.append(row)
    if rows:
        new = not path.exists()
        with path.open("a", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=LOG_COLUMNS)
            if new:
                writer.writeheader()
            writer.writerows(rows)
    return len(rows)
