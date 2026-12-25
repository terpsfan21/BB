"""Vintage timing, information lags and leakage controls: items 5 and 9."""
import numpy as np
import pandas as pd
from research_v3.basket import early
from research_v3.openers.data import raw
from .baselines import ols, projection, update
from .common import KEY, everything, est, fold, hits, ratio, save, sets, slope_corr

LAGS = (1, 2, 4, 7, 10, 14)
PLACEBO = 2000
SHUFFLES = 20


def vintage():
    """Does a rating snapshot dated the day before a game already contain that game?

    For consecutive games k-1 and k of a team, S(k) is the snapshot dated one day before game k. Its change
    from S(k-1) must follow the result of game k-1 and must not follow the result of game k. The last column
    repeats the test on S(k+1), which legitimately contains game k, to show what a leak would look like.
    """
    g = raw()
    g = g[g.season.ge(2021)]
    parts = []
    for i in (1, 2):
        parts.append(pd.DataFrame(dict(season=g.season, team=g[f'team{i}'], date=g.date, rate=g[f't{i}_tm_adjoe'] + g[f't{i}_tm_adjde'],
            pace=g[f't{i}_tm_adjt'], surprise=g.total - g.close_total, poss=g.poss - (g.t1_tm_adjt + g.t2_tm_adjt)/2)))
    t = pd.concat(parts).sort_values(['season', 'team', 'date'], kind='stable')
    t = t[~t.duplicated(['season', 'team', 'date'], keep=False)]
    s = t.groupby(['season', 'team'])
    rows = []
    for col, res in [('rate', 'surprise'), ('pace', 'poss')]:
        z = pd.DataFrame(dict(season=t.season, change=t[col] - s[col].shift(1), previous=s[res].shift(1), own=t[res],
                              following=s[res].shift(-1), next_change=s[col].shift(-1) - t[col])).dropna()
        for season, q in z.groupby('season'):
            r = lambda a, b: q[a].corr(q[b], method='spearman')
            rows.append(dict(season=season, rating='adjusted scoring' if col == 'rate' else 'adjusted tempo', n=len(q),
                r_change_with_previous_game=r('change', 'previous'), r_change_with_own_game=r('change', 'own'),
                r_change_with_following_game=r('change', 'following'),
                r_if_snapshot_contained_game=r('next_change', 'own'), standard_error=1/np.sqrt(len(q))))
    save('vintage', rows)


def lagged(d):
    """V3, V4 and the market-free ridge rebuilt with staler ratings. D4 is the archived setting."""
    lag = pd.read_parquet('work4/lagged.parquet')
    b0 = d.merge(lag.drop(columns=['date', 'move_actual']), on=KEY, validate='1:1')
    np.testing.assert_allclose(b0.D4, b0.V3, atol=1e-8)
    a = everything()
    y = a.move_actual.to_numpy()
    gaps = {k: projection(k).to_numpy()[a.rowid] - a.open_total.to_numpy() for k in LAGS}
    rows = []
    for k, b in sets(b0):
        ref = None
        for j in LAGS:
            v3 = b[f'D{j}'].to_numpy()
            v4 = update(b, v3)
            past = a.season.between(2018, k['season']-1).to_numpy() & np.isfinite(gaps[j])
            c = ols(gaps[j][past][:, None], y[past], 0)
            m = pd.DataFrame(dict(rowid=a.rowid, book=a.book, season=a.season, gap=gaps[j]))
            gap = b[KEY].merge(m, on=KEY, validate='1:1').gap.to_numpy()
            pv = np.where(np.isfinite(gap), c[0] + c[1]*gap, 0)
            row = dict(**k, lag_days=j, n=len(b))
            for name, p in [('V3', v3), ('V4', v4), ('V3A_gap', pv)]:
                x, lo, hi, dr = ratio(b.week, hits(b.y, p))
                row.update({name+'_acc': x, name+'_lo': lo, name+'_hi': hi, name+'_mae': np.abs(p-b.y).mean()})
            row['V3_r'] = np.corrcoef(v3, b.y)[0, 1]
            row['V3_r_final_minus_close'] = np.corrcoef(v3, b.total-b.close_total)[0, 1]
            rows.append(row)
    save('lags', rows)


def residuals(d):
    """If results leaked into any input it would predict the final score beyond the close."""
    from research_v4.models import features
    g = raw()
    # Positive control: V3A ridge scored with snapshots dated after the game was played.
    names = ['adjoe', 'adjde', 'adjt']
    late = early.snapshots(g, 4)
    for i in (1, 2):
        t = pd.concat([pd.DataFrame(dict(season=g.season, team=g[f'team{j}'], rated=g.date, **{n: g[f't{j}_tm_{n}'] for n in names})) for j in (1, 2)])
        t = t.dropna().drop_duplicates(['season', 'team', 'rated'], keep=False).sort_values('rated')
        want = pd.DataFrame(dict(idx=g.index, season=g.season, team=g[f'team{i}'], cut=g.date)).sort_values('cut')
        m = pd.merge_asof(want, t, left_on='cut', right_on='rated', by=['season', 'team'], direction='forward',
                          allow_exact_matches=False).set_index('idx')
        for n in names:
            late[f'{n}{i}'] = m[n]
    leak, _ = early.walk(g, early.design(late), g.total)
    rng = np.random.default_rng(4242)
    rows = []
    for k, b in sets(d):
        e = (b.total - b.close_total).to_numpy()
        x = features(b)
        tests = {'V3': b.V3, 'V4': b.V4, 'F minus close': b.F - b.close_total, 'V3A minus close': b.v3a_gap + b.open_total - b.close_total,
                 'V3A leaky control minus close': pd.Series(leak.to_numpy()[b.rowid], index=b.index) - b.close_total,
                 'ratings strength_gap': x.strength_gap, 'raw pace x efficiency minus close': b.pre_gap + b.open_total - b.close_total}
        for name, v in tests.items():
            ok = np.isfinite(v.to_numpy())
            _, r = slope_corr(b.week[ok], v[ok], e[ok])
            rows.append(dict(**k, test=name, n=int(ok.sum()), **est('r', r), smallest_detectable_r=2.8/np.sqrt(ok.sum())))
        # All model inputs at once: largest absolute correlation against a within-week shuffle of the residual.
        z = x.to_numpy(float)
        z = (z - z.mean(0))/np.where(z.std(0) > 1e-9, z.std(0), np.inf)
        s = lambda v: np.abs(z.T@((v-v.mean())/v.std()))/len(v)
        obs = s(e)
        wk = b.week.to_numpy()
        null = np.array([s(e[_shuffle(wk, rng)]).max() for _ in range(500)])
        rows.append(dict(**k, test=f'largest of {z.shape[1]} inputs: {x.columns[obs.argmax()]}', n=len(b), r=obs.max(),
                         r_lo=np.nan, r_hi=np.nan, smallest_detectable_r=np.quantile(null, .95), p=(1+(null >= obs.max()).sum())/501))
    save('residual_leak', rows)


def _shuffle(group, rng):
    """Permutation of positions inside each group."""
    base = np.argsort(group, kind='stable')
    out = np.empty(len(group), int)
    out[base] = np.lexsort((rng.random(len(group)), group))
    return out


def placebo(d):
    """Label and forecast shuffles. Within-week and within-day shuffles keep any common drift."""
    rows = []
    for k, b in sets(d):
        rng = np.random.default_rng(7100 + k['season'])
        for m in ('V3', 'V4', 'persist'):
            y, p = b.y.to_numpy(), b[m].to_numpy()
            obs = np.nanmean(hits(y, p))
            for unit in ('week', 'date'):
                g = pd.factorize(b[unit])[0]
                sy, sp, changed = np.sign(y), np.sign(p), (y != 0).sum()
                null = np.array([.5 + .5*(sy[_shuffle(g, rng)]@sp)/changed for _ in range(PLACEBO)])
                rows.append(dict(**k, model=m, test=f'labels shuffled within {unit}', observed=obs, null_mean=null.mean(),
                    null_p95=np.quantile(null, .95), null_max=null.max(), p=(1 + (null >= obs).sum())/(PLACEBO+1), draws=PLACEBO))
    # Refit V3 after shuffling its training labels within book-season-week. Nothing real can be learned.
    for season in (2024, 2025, 2026):
        f = fold(season)
        wk = pd.factorize(pd.Series(f.weeks))[0]
        rng = np.random.default_rng(season)
        fits = [f.refit(f.labels[_shuffle(wk, rng)]) for _ in range(SHUFFLES)]
        allrand = [f.refit(rng.permutation(f.labels)) for _ in range(SHUFFLES)]
        for k, b in sets(d):
            if k['season'] != season:
                continue
            obs = np.nanmean(hits(b.y, b.V3))
            for name, ms in [('V3 refitted on labels shuffled within week', fits), ('V3 refitted on fully shuffled labels', allrand)]:
                a = np.array([np.nanmean(hits(b.y, f(b, m))) for m in ms])
                rows.append(dict(**k, model='V3', test=name, observed=obs, null_mean=a.mean(), null_p95=np.quantile(a, .95),
                                 null_max=a.max(), p=(1 + (a >= obs).sum())/(len(a)+1), draws=len(a)))
    save('placebo', rows)


def isolation(d):
    """Corrupt every label and price after the cutoff and confirm that forecasts for the week do not move."""
    rows = []
    for k, b in sets(d):
        wk = np.sort(b.week.unique())
        w = wk[len(wk)*2//3]
        z = b.copy()
        late = z.date >= w - pd.Timedelta(days=7)
        z.loc[late, 'y'] = 500.
        a, c = update(b, b.V3), update(z, b.V3)
        now = b.week.eq(w).to_numpy()
        after = (b.week > w + pd.Timedelta(days=14)).to_numpy()
        rows.append(dict(**k, week=str(w)[:10], games=int(now.sum()), max_change_same_week=np.abs(a-c)[now].max(),
                         max_change_later_weeks=np.abs(a-c)[after].max() if after.any() else np.nan))
    # Same question for the V3 inputs, on dates the earlier audit did not use.
    from research_v4.audit import leakage as audit
    g = audit.load_games()
    for day in ('2026-01-17', '2026-03-05', '2024-01-20'):
        for r in audit.challenge(g, pd.Timestamp(day)):
            rows.append(dict(book='all', season=pd.Timestamp(day).year, week=day, games=int(r['fixtures']),
                             block='V3 ' + r['block'], max_change_same_week=float(r['max_change'])))
    save('isolation', rows, 12)


def run(d):
    vintage()
    lagged(d)
    residuals(d)
    placebo(d)
    isolation(d)
