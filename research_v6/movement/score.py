"""Paired tests. Every number compares forecasts on the same games; weeks are the resampling unit."""
import numpy as np
from scipy.stats import t as student
from research_v5.study.metrics import contrast, interval, MIN_WEEKS


def paired(frames, gain, keep=None):
    """Mean per-game gain with week-block interval and p-value. Seasons are weighted by their games."""
    total = games = var = 0.
    df, draws, weeks = 0, 0., 0
    for i, f in enumerate(frames):
        g = gain(f)
        m = np.ones(len(g), bool) if keep is None else keep(f)
        w, n = np.bincount(f.week[m], g[m], f.W), np.bincount(f.week[m], minlength=f.W)
        mean, size = w.sum()/n.sum(), n.sum()
        u = (w-mean*n)*(f.W/(f.W-1))**.5
        total, games, var, df = total+size*mean, games+size, var+u@u, df+f.W-1
        with np.errstate(invalid='ignore'):             # a draw can miss every week that holds a sparse bin
            draws = draws+size*(f.draws@w)/(f.draws@n)
        weeks += (n > 0).sum()
    out = dict(n=int(games), diff=total/games)
    if weeks >= MIN_WEEKS:
        out['lo'], out['hi'] = interval(draws/games)
        se = var**.5/games
        out['p'] = float(2*student.sf(abs(out['diff'])/se, df)) if se > 1e-12 else 1.
    return out


def log_loss(y, p):
    p = p.clip(1e-5, 1-1e-5)
    return -(y*np.log(p)+(1-y)*np.log1p(-p))


def live_sides(d, score, first_season=2019, enough=150):
    """Weekly cut-off that would have picked the same share of past games as |V4| >= 1. No labels, no season-end ranking."""
    from .models import folds, groups
    side, size, v4 = np.zeros(len(d)), np.abs(score), d.V4.abs().to_numpy()
    season = d.season.to_numpy()
    for (book, year), ix in groups(d).items():
        if year < 2024:
            continue
        old = np.flatnonzero((season < year) & (season >= first_season))
        for _, new, past in folds(d, ix):
            pool = past if len(past) >= enough else old
            k = int((v4[pool] >= 1).sum())
            cut = np.sort(size[pool])[::-1][k-1]
            side[new] = np.where(size[new] >= cut, np.sign(score[new]), 0)
    return side


def pick_tests(frames, side, base, metrics=('clv', 'price_clv', 'accuracy', 'roi')):
    """Candidate picks against V4 picks. Mean per pick, plus how many picks each made."""
    a, b = ([s[f.d.pos.to_numpy()] for f in frames] for s in (side, base))
    na, nb = (int(sum((s != 0).sum() for s in q)) for q in (a, b))
    return [dict(metric=r['metric'], value=r['candidate_value'], baseline_value=r['baseline_value'], picks=na,
                 baseline_picks=nb, n=min(na, nb), **{k: r[k] for k in ('diff', 'lo', 'hi', 'p') if k in r})
            for r in contrast(frames, a, b, metrics)]
