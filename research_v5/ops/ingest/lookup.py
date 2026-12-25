"""What the live engine reads: game identity and the newest sealed states.  Standard library only at import time."""
import datetime as dt
import json
import os
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
OPS = Path(os.environ.get("CBB_OPS_DIR", ROOT / "data/raw/v5_ops"))
EAST = ZoneInfo("America/New_York")
TOLERANCE = dt.timedelta(hours=6)
KEYS = ("game_id", "tip_utc", "team1", "team2", "date", "muid", "neutral")
# reasons that say something about the game itself; they withdraw an older state, unlike a tip that has simply passed
WITHDRAWS = ("missing team", "invalid schedule", "started or tip date mismatch", "missing embargoed rating", "missing eligible box history", "nonfinite")


def utc(x):
    t = x if isinstance(x, dt.datetime) else dt.datetime.fromisoformat(str(x))
    if t.utcoffset() is None:
        raise ValueError("timezone required")
    return t.astimezone(dt.timezone.utc)


def usable(g):
    """A game that is on, between two known teams, under its ESPN id."""
    return bool(g["scheduled"] and g["team1"] and g["team2"] and g["game_id"].isdigit())


@lru_cache(maxsize=4)
def _identity(path, mtime):
    d = json.loads(Path(path).read_text())
    pairs = defaultdict(list)
    for g in d["games"]:
        if usable(g):
            pairs[frozenset((g["team1"], g["team2"]))].append(g)
    return d, pairs


def identity(path=None):
    path = Path(path or OPS / "identity.json")
    return _identity(str(path), path.stat().st_mtime_ns)


@lru_cache(maxsize=4096)
def _norm(name):
    from src.integrity.quotes import norm_team                       # the project's one spelling rule
    return norm_team(name)


def match(away, home, commence_utc, path=None):
    """The one scheduled D1 game a listing names, or None.  Exact names or a listed alias only; two candidates are no match.
    Tolerance: the listed time within 6 hours of our tip, or on the same Eastern date.
    flipped: the listing's home team is our team1.  At a neutral site that is only a label: flipped stays False, neutral_flip is True."""
    d, pairs = identity(path)
    a, h = (d["names"].get(_norm(x)) for x in (away, home))
    if not a or not h or a == h:
        return None
    t = utc(commence_utc)
    day = t.astimezone(EAST).date().isoformat()
    hits = [g for g in pairs.get(frozenset((a, h)), []) if g["date"] == day or g["tip_utc"] and abs(utc(g["tip_utc"]) - t) <= TOLERANCE]
    if len(hits) != 1:
        return None
    g = hits[0]
    other = h == g["team1"]
    return dict({k: g[k] for k in KEYS}, flipped=other and not g["neutral"], neutral_flip=other and bool(g["neutral"]))


def schedule(path=None):
    """Every D1 game from 2 days ago to 6 days ahead that was played or is still on."""
    return [{k: g[k] for k in KEYS} for g in identity(path)[0]["games"] if usable(g)]


def intact(s):
    from research_v4.pregame.pricing import MODEL_SHA, PRE_SHA, VERSION, digest
    return (s["simulation"] is False and s["model_sha256"] == MODEL_SHA and s["pre_model_sha256"] == PRE_SHA and s["model_version"] == VERSION
            and s["state_sha256"] == digest({k: v for k, v in s.items() if k != "state_sha256"}) and s["manifest_sha256"] == digest(s["manifest"]))


def load_states(slate=None, before=None, ops=None):
    """{game_id: newest valid ready state completed strictly before `before`} (default now).
    slate: 'YYYY-MM-DD', 'all', or None for yesterday onwards.  A newer revision that found something wrong with a game withdraws the older
    state; one made after the game had started does not."""
    before = utc(before) if before else dt.datetime.now(dt.timezone.utc)
    recent = (dt.datetime.now(EAST).date() - dt.timedelta(days=1)).isoformat()
    files = []
    for path in (Path(ops or OPS) / "states").glob("*/*.jsonl"):
        if slate not in (None, "all") and path.parent.name != slate or slate is None and path.parent.name < recent:
            continue
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        if rows and utc(rows[0]["asof"]) < before:                  # one completion time per file
            files.append((utc(rows[0]["asof"]), path.parent.name, rows))
    out = {}
    for at, day, rows in sorted(files, key=lambda f: f[:2]):
        listed = {s["game_id"]: s for s in rows}
        for g, (d, s) in list(out.items()):
            gone = g not in listed and d == day and "" not in listed or g in listed and listed[g]["status"] != "ready" and listed[g]["reason"].startswith(WITHDRAWS)
            if gone and at < utc(s["tip_utc"]):
                del out[g]
        out.update({g: (day, s) for g, s in listed.items() if s["status"] == "ready" and utc(s["asof"]) < before and intact(s)})
    return {g: s for g, (_, s) in out.items()}
