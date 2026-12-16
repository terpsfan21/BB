"""Frames, walk-forward scoring and grading used by every audit study.  The study's own code
(src/spread_study.py, src/spread_factors_study.py) is imported and reused unchanged."""
import numpy as np
import pandas as pd

from common import PRIV, ORIG_SPREADS, ROOT, record
import spread_study as S
import spread_factors_study as F

CORR_SPREADS = PRIV / "closing_spreads_corrected.parquet"
ALPHA = F.ALPHA
FIRST_TEST = F.FIRST_TEST
EXTRA = ["team1", "team2", "neutral", "game_type", "overtimes", "day_of_season", "t1_tm_asof", "t2_tm_asof",
         "t1_tm_barthag", "t2_tm_barthag"]
KEEP = ["season", "muid", "date", "actual", "market_margin", "cover", "torvik", "sbr_margin", "cbbd_margin", "spread_source"]
OPTIONAL = ["tier", "confidence", "open_margin", "books", "sbr_src", "cbbd_src"]
_games = None


def games():
    global _games
    if _games is None:
        _games = pd.read_parquet(ROOT / "data/processed/games.parquet")
    return _games


def loaded(path, drop_suspect=True):
    """The original study's eligibility: its loader (3-point source clash dropped), then the suspect rule."""
    S.SPREADS = path
    g = S.load()
    return g[~g.suspect] if drop_suspect else g


def frames(path, drop_suspect=True, spreads=None):
    """-> (frame for variants A/B with the 33 frozen factors, frame for variant C with the 24 signed inputs)."""
    sp = loaded(path, drop_suspect) if spreads is None else spreads
    gm = games()
    cols = ["season", "muid", "t1_tm_adjt", "t2_tm_adjt", "t1_ret_min", "t2_ret_min", "t1_new_coach", "t2_new_coach"]
    keep = KEEP + [c for c in OPTIONAL + ["suspect"] if c in sp.columns]
    g = sp[keep].merge(gm[[c for c in gm.columns if c in cols or "_s_" in c or c in EXTRA]], on=["season", "muid"]).reset_index(drop=True)
    g["home_err"] = g.actual - g.market_margin
    g["fav"] = np.where(g.market_margin >= 0, 1.0, -1.0)
    g["fav_err"] = g.home_err * g.fav
    frozen = F.model_features(g, F.V1["lgm"])[F.V1["features"]]
    signed = F.signed_features(g)
    meta = keep + ["home_err", "fav_err", "fav"] + EXTRA + ["t1_ret_min", "t2_ret_min", "t1_new_coach", "t2_new_coach", "t1_s_gp", "t2_s_gp"]
    a = pd.concat([g[meta], frozen], axis=1).dropna(subset=list(frozen.columns))
    c = pd.concat([g[meta], signed], axis=1).dropna(subset=list(signed.columns))
    return a, list(frozen.columns), c, list(signed.columns)


def fit(train, features, target, alpha=ALPHA):
    mean, sd = train[features].mean(), train[features].std().replace(0, 1)
    x, y = ((train[features] - mean) / sd).to_numpy(), train[target].to_numpy()
    beta = np.linalg.solve(x.T @ x + alpha * np.eye(x.shape[1]), x.T @ (y - y.mean()))
    return mean, sd, beta


def walk(frame, features, target="home_err", alpha=ALPHA, train_frame=None, first=FIRST_TEST, keep_beta=False):
    """Each season scored by a ridge fit on earlier seasons only (standardised on those seasons).
    `train_frame` lets the training rows come from a different table than the scored rows."""
    train_frame = frame if train_frame is None else train_frame
    parts, betas = [], {}
    for season in sorted(s for s in frame.season.unique() if s >= first):
        train, test = train_frame[train_frame.season < season], frame[frame.season == season].copy()
        mean, sd, beta = fit(train, features, target, alpha)
        test["signal"] = ((test[features] - mean) / sd).to_numpy() @ beta
        betas[season] = beta
        parts.append(test)
    out = pd.concat(parts)
    return (out, betas) if keep_beta else out


def graded(scored, variant="C"):
    s = scored.copy()
    s["side"] = np.sign(s.signal) * (s.fav if variant == "B" else 1.0)
    s["result"] = s.cover * s.side
    s["cover_margin"] = s.side * (s.actual - s.market_margin)
    return s


def rec(rows, **kw):
    r = record(rows.result, rows.date.values, **kw)
    if len(rows):
        r["abs_signal"] = float(rows.signal.abs().mean())
        r["cover_margin"] = float(rows.cover_margin.mean())
    return r
