"""Shared inputs for the independent audit.  Reads logs and private archives; never writes under frozen/ or data/forward/."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
for p in ("src", "audit/independent"):
    if str(ROOT / p) not in sys.path:
        sys.path.insert(0, str(ROOT / p))
from integrity import clv as CLV  # noqa: E402
from integrity import grading as G  # noqa: E402
from integrity import live as L  # noqa: E402
from integrity import quotes as IQ  # noqa: E402
from integrity import records as R  # noqa: E402

FWD = ROOT / "data/forward"
RAW = ROOT / "data/raw"
PRIV = RAW / "independent_audit"            # private, git-ignored: bet-level files that carry PropLine quotes
CACHE = RAW / "independent_audit_cache"     # rebuilt on demand, never backed up
OUT = ROOT / "reports/independent_audit"
RESULTS = OUT / "results.json"
SEED = 20261221
PRIV.mkdir(parents=True, exist_ok=True)
CACHE.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)


def save(section, value):
    """Merge one section into the machine-readable results file."""
    data = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    data[section] = value

    def plain(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else round(float(o), 6)
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, (pd.Timestamp, Path)):
            return str(o)
        raise TypeError(type(o))

    def clean(o):
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (float, np.floating)):
            return None if not np.isfinite(o) else round(float(o), 6)
        return o
    RESULTS.write_text(json.dumps(clean(data), indent=1, default=plain, sort_keys=True) + "\n")


def finals():
    """gid -> (away, home).  Torvik scores as exported to the hub (data/forward/finals_2027.csv)."""
    f = pd.read_csv(FWD / "finals_2027.csv")
    return {r.gid: (int(r.away_pts), int(r.home_pts)) for r in f.itertuples()}


def projections():
    p = RAW / "leans/my_projection.csv"
    return pd.read_csv(p).drop_duplicates("gid").set_index("gid").torvik_spread if p.exists() else None


_v = None


def validated():
    """The whole PropLine archive with a status on every spread and total quote (cached privately)."""
    global _v
    if _v is None:
        cache = CACHE / "validated_quotes.parquet"
        newest = max(p.stat().st_mtime for p in [RAW / "propline/quotes.csv", *(RAW / "propline/daily").glob("*.gz"), ROOT / "src/integrity/quotes.py"])
        if cache.exists() and cache.stat().st_mtime > newest:
            _v = pd.read_parquet(cache)
        else:
            _v, m = IQ.run(RAW / "propline", FWD / "predictions.csv", projections())
            _v.to_parquet(cache, index=False)
            m.to_csv(PRIV / "event_matches.csv", index=False)
    return _v


by_game = R.by_game


def espn_totals(pred, v=None):
    return R.espn_totals(FWD / "lines.csv", pred, v)


date_boot, wilson = L.date_boot, L.wilson
