"""Shadow replay independent of the curated alias table or previous ESPN mappings."""
from collections import Counter, defaultdict
import re

import pandas as pd

from .match import KEY, SCHEDULE


def token(name):
    return re.sub("[^a-z0-9]", "", str(name).lower().replace("state", "st").replace("saint ", "st "))


def calendar(d, source):
    slots = defaultdict(list)
    cols = ["date", "home_id", "away_id", "home", "away"] if source else ["date", "team1", "team2"]
    for row in d[cols].itertuples(index=False, name=None):
        date, a, b = row[:3]
        name_a, name_b = row[-2:]
        slots[date, token(name_b)].append(a)
        slots[date, token(name_a)].append(b)
    return {key: values[0] for key, values in slots.items() if len(values) == 1}


def learn(g, events):
    left, right = calendar(g, False), calendar(events, True)
    votes = Counter((right[k], left[k]) for k in left.keys() & right.keys())
    candidates = defaultdict(list)
    for (cbid, name), support in votes.items():
        if support >= 4:
            candidates[cbid].append(name)
    return {k: v[0] for k, v in candidates.items() if len(v) == 1}


def shadow(g, events, lag=1):
    """lag=0 is a retrospective identity audit only, never a prediction input."""
    g = g[SCHEDULE]
    links = []
    for season in sorted(g.season.unique()):
        names = learn(g[g.season == season-lag], events[events.season == season-lag])
        fixtures = defaultdict(list)
        for row in events[events.season == season].itertuples(index=False):
            if row.home_id in names and row.away_id in names:
                fixtures[row.date, frozenset((names[row.home_id], names[row.away_id]))].append(row.game_id)
        for row in g[g.season == season].itertuples(index=False):
            ids = fixtures.get((row.date, frozenset((row.team1, row.team2))), [])
            if len(ids) == 1:
                links.append((season, row.muid, ids[0]))
    return pd.DataFrame(links, columns=KEY + ["other_id"])


def verify(g, e, d):
    for name, lag in [("prior_schedule", 1), ("same_season_audit", 0)]:
        q = d.merge(shadow(g, e, lag), on=KEY, how="left", validate="1:1")
        if (q.other_id.notna() & q.game_id.notna() & q.other_id.ne(q.game_id)).any():
            raise ValueError("Independent calendar disagrees, quarantine before grading")
        d[name] = (q.other_id.eq(q.game_id) & q.game_id.notna()).fillna(False)
    d["verified_identity"] = (d.status.eq("exact") & ~d.role_conflict
                              & ~d.source_check.eq("source_conflict")
                              & (d.prior_schedule | d.same_season_audit | d.source_check.eq("confirmed")))
    return d

