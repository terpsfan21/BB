"""The one evaluation path every candidate goes through, and the checks that it does not leak."""
import numpy as np
import pandas as pd
from research_v5.study.data import EMBARGO, attach_v4
from research_v5.study.movement import crps
from . import adaptive
from .models import EVENTS, GRID, KAPPAS, STAGED, groups, median, rounded, walk
from .score import live_sides

FIRST = 2019                    # first season with walk-forward forecasts, used for tuning only
DISTRIBUTIONS = ['E0', 'E1', 'E2', *STAGED]
ADAPTIVE = ['R1', 'R2', 'R3', 'R4']


def tune(d, raw, season):
    """kappa with the lowest walk-forward CRPS on seasons before `season`. 300 when there are none."""
    old = np.flatnonzero((d.season.to_numpy() < season) & (d.season.to_numpy() >= FIRST))
    y = rounded(d.move_actual.to_numpy(float))
    table = {(k, c): crps(raw[k, c][old], y[old]).mean() for k in STAGED for c in KAPPAS} if len(old) else {}
    return {k: min(KAPPAS, key=lambda c: table[k, c]) if table else 300 for k in STAGED}, table


def pipeline(d, last=2026):
    """Everything from V4 to weekly picks. Returns distributions, point forecasts, picks and audit tables."""
    targets = [k for k in groups(d) if FIRST <= k[1] <= last]
    raw, log = walk(d, targets)
    season = d.season.to_numpy()
    pmf = {k: raw[k] for k in ('base', 'E0', 'E1', 'E2')}
    pmf.update({k: np.full(raw['E0'].shape, np.nan) for k in STAGED})
    point = {'L': np.full(len(d), np.nan)}
    choices = []
    for year in sorted({y for _, y in targets}):
        best, table = tune(d, raw, year)
        m = season == year
        for k in STAGED:
            pmf[k][m] = raw[k, best[k]][m]
        point['L'][m] = raw['L', best['Sb']][m]
        choices += [dict(season=year, model=k, chosen=best[k], **{f'crps_{c}': table.get((k, c), np.nan) for c in KAPPAS}) for k in STAGED]
    for k in DISTRIBUTIONS:
        point[k+' median'], point[k+' mean'] = median(pmf[k]), pmf[k]@GRID
    adapted, fired, strength = adaptive.rules(d)
    point.update({k: adapted[k] for k in ADAPTIVE})
    score = {k: point[k] for k in (*[m+' mean' for m in DISTRIBUTIONS], 'L', *ADAPTIVE)}
    score.update({k+' net P1': pmf[k][:, EVENTS['up1']].sum(1)-pmf[k][:, EVENTS['down1']].sum(1) for k in DISTRIBUTIONS})
    ready = np.isin(season, [y for _, y in targets])
    usable, side = d[ready].reset_index(drop=True), {k: np.zeros(len(d)) for k in score}
    for k, v in score.items():
        side[k][ready] = live_sides(usable, v[ready])
    v4 = d.V4.to_numpy()
    side['V4'] = np.where(abs(v4) >= 1, np.sign(v4), 0)
    side['V3'] = np.where(abs(d.V3) >= 1, np.sign(d.V3), 0)
    return dict(pmf=pmf, point=point, side=side, raw=raw, oracle=adapted['oracle'], log=log, choices=pd.DataFrame(choices),
                fired=fired, strength=strength)


def altered_future(d, base, seed=77):
    """Replace everything after a date with noise and rerun the whole pipeline. Earlier output must be identical."""
    rng, rows = np.random.default_rng(seed), []
    for (book, year), ix in groups(d).items():
        if year < 2024:
            continue
        cut = d.date.iloc[ix].sort_values().iloc[len(ix)//2]
        late = ((d.date >= cut) | (d.season > year)).to_numpy()
        n, bad = late.sum(), d.copy()
        bad.loc[late, 'open_total'] = rng.choice(np.arange(120, 170, .5), n)
        bad.loc[late, 'move_actual'] = rng.choice(np.arange(-8, 8.5, .5), n)
        bad['close_total'] = bad.open_total+bad.move_actual
        bad.loc[late, 'G'], bad.loc[late, 'sk'] = rng.normal(0, 3, n), rng.normal(0, .1, n)
        for c in ('open_over', 'open_under'):
            bad.loc[late, c] = rng.choice([-120., -115, -110, -105, 100], n)
        new = pipeline(attach_v4(bad), last=year)
        before, after = ix[~late[ix]], ix[late[ix]]
        gap = {}
        for part, ref in (('distributions', 'pmf'), ('points', 'point'), ('picks', 'side')):
            diff = {k: np.abs(new[ref][k]-v) for k, v in base[ref].items()}
            gap[part] = float(np.max([v[before].max() for v in diff.values()]))        # a NaN here also fails
            assert gap[part] < 1e-9, (book, year, part)
            # The base rate sees labels only, and in the four-week ESPN BET season no later week learns from altered ones.
            still = [k for k, v in diff.items() if k != 'base' and not v[after].max() > 0]
            assert not still, (book, year, part, still)
        same = new['choices'].merge(base['choices'], on=['season', 'model']).eval('chosen_x == chosen_y')
        assert same[new['choices'].season <= year].all()
        rows.append(dict(book=book, season=year, rows_altered=int(n), earlier_games=len(before),
                         **{f'largest_change_in_{k}': v for k, v in gap.items()}))
    return pd.DataFrame(rows)


def shuffled(d, base, draws=8, seed=505):
    """Moves permuted inside each book-week with the weekly mean removed. Nothing should be predictable."""
    rng, acc = np.random.default_rng(seed), {}
    blocks = list(d.groupby(['season', 'book', 'monday']).indices.values())
    y0 = d.move_actual.to_numpy(float)
    for r in range(draws+1):
        q, out = d, base
        if r:
            y = y0.copy()
            for ix in blocks:
                y[ix] = y0[rng.permutation(ix)]
                y[ix] -= y[ix].mean()
            # Random rounding back to half points: ordinary rounding would leave each week a small common offset.
            q = attach_v4(d.assign(move_actual=np.floor(2*y+rng.random(len(y)))/2))
            out = pipeline(q)
        y = q.move_actual.to_numpy(float)
        for (book, year), ix in groups(d).items():
            if year < 2024:
                continue
            for k, p in out['point'].items():
                t, f, s = y[ix], p[ix], out['side'].get(k, out['side'].get(k.replace('median', 'mean')))[ix]
                up, down = (g*t > 0 for g in (1, -1))
                live = f != 0
                enough = min((live & up).sum(), (live & down).sum()) >= 30       # shuffled medians are almost always zero
                name = k.split()[0]
                gain = (crps(out['pmf']['base'][ix], rounded(t))-crps(out['pmf'][name][ix], rounded(t))).mean() if name in out['pmf'] else np.nan
                acc.setdefault((book, year, k), []).append((
                    .5*((f[live & up] > 0).mean()+(f[live & down] < 0).mean()) if enough else np.nan,
                    abs(t).mean()-abs(t-f).mean(), gain, (t*s)[s != 0].mean() if (s != 0).sum() >= 30 else np.nan))
    rows = []
    for (book, year, k), v in acc.items():
        real, null = np.array(v[0]), np.array(v[1:])
        rec = dict(book=book, season=year, forecast=k, shuffles=draws)
        for j, m in enumerate(('balanced_accuracy', 'mae_gain_over_no_move', 'crps_gain_over_base_rate', 'clv_of_picks')):
            rec[m+'_real'], rec[m+'_shuffled'] = real[j], np.nanmean(null[:, j]) if np.isfinite(null[:, j]).any() else np.nan
        rows.append(rec)
    return pd.DataFrame(rows)


def embargo_check(log):
    seen = log.last_label.notna()
    assert (log.last_label[seen] < log.week[seen]-EMBARGO).all() and (log.earlier_last_season < log.season).all()
    return int((log.week-log.last_label)[seen].dt.days.min())
