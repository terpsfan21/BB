"""Reconstruct G, apportion its output and test its inputs on prior-season fits."""
from collections import Counter
import numpy as np
import pandas as pd
from scipy.stats import t
from sklearn.linear_model import Ridge

from research_v3.basket.internal import BLOCKS
from research_v3.openers.curve import SLOPE
from research_v4.models import OUT, SRC, features, holm, panel

DEST = OUT / 'explain'
GROUPS = {k: v.split() for k, v in {
    'defense': 'defense3 forced steals blocks box_def_three box_def_to box_def_block box_def_efg',
    'form': 'box_ewm_eff box_ewm_pace',
    'fouls': 'allow_ft ftr foul match_ftr box_close_ft box_foul_rate box_overtime box_def_ftr',
    'shooting': 'off3 off2 ft box_three box_two box_free box_efg box_three_variance box_recent_three',
    'three_attempts': 'threes allow3 three_gap match_threes box_att3 box_three_volume_sd',
    'rebounding': 'offensive_reb allow_reb match_offensive_reb box_orb box_allow_orb',
    'ball_control': 'turnovers assists match_turnovers',
    'tempo': 'tempo_gap tempo tempo_interaction pace box_pace box_pace_gap',
    'adjusted': 'strength strength_gap efficiency',
    'box_scoring': 'points allowed box_off box_def box_eff_gap box_sos_off box_sos_def box_interaction',
    'environment': 'league_total box_environment',
    'history': 'early box_early no_vintage box_h2_share_proxy',
    'schedule': 'neutral box_neutral rest rest_gap busy conf tourney campus_km tz known_trip',
    'elo': 'elo elo_gap home_strength',
    'opener': 'opener',
    'gaps': 'pace_adjusted_gap simple_gap',
}.items()}
FOCUS = ('defense', 'form', 'fouls', 'shooting', 'three_attempts', 'rebounding')
SIX = sum((GROUPS[g] for g in FOCUS), [])
EXTRA = {f'v3_{k}': ['box_' + c for c in BLOCKS[k]]
         for k in ('defense', 'form', 'foul_proxy', 'shooting', 'stability', 'rebounding')}
MODERATORS = {'defense': 'tempo', 'fouls': 'strength_gap', 'form': 'early',
              'shooting': 'simple_gap', 'three_attempts': 'simple_gap', 'rebounding': 'tempo'}
REPEATS = 64


def validate_groups(names):
    if Counter(sum(GROUPS.values(), [])) != Counter(names) or len(set(names)) != len(names):
        raise ValueError('Feature groups must partition G exactly')


def linear_shap(a, b, model):
    """Exact interventional SHAP for the fitted linear map in clipped z coordinates."""
    origin = a.mean(axis=0)
    phi = (b - origin) * model.coef_
    base = model.intercept_ + origin @ model.coef_
    np.testing.assert_allclose(base + phi.sum(axis=1), model.predict(b), atol=1e-10)
    return base, phi


def split_open(raw, mean, sd, coef, intercept):
    """Two players (opening line, all basketball) with training-mean reference.

    Rebuild all three line-dependent features for every coalition before clipping.
    """
    delta = raw - mean
    line = np.outer(delta.opener, [SLOPE.get(k, 0.) for k in raw])
    def effect(x):
        return np.clip(x / sd.to_numpy(), -5., 5.) @ coef
    observed = delta.to_numpy()
    full = effect(observed)
    line_part = .5 * (effect(line) + full - effect(observed - line))
    point = effect(observed + np.array([SLOPE.get(k, 0.) for k in raw])) - full
    return pd.DataFrame({'reference': intercept, 'line': line_part, 'basket': full - line_part,
                         'one_more_point': point})


def conditional_permutation(a, b, target, pred, model, take, blocks, orders):
    """Hold complementary features fixed, permute innovations in the group's score."""
    keep = ~take
    score_train = a[:, take] @ model.coef_[take]
    score_test = b[:, take] @ model.coef_[take]
    aux = Ridge(alpha=.001 * len(a)).fit(a[:, keep], score_train)
    resid = score_test - aux.predict(b[:, keep])
    np.testing.assert_array_equal(blocks[orders], np.broadcast_to(blocks, orders.shape))
    loss = abs(pred - target)
    delta = abs((pred - target - resid)[None, :] + resid[orders]) - loss
    return delta.mean(axis=0), delta.mean(axis=1)


def permutations(fold, repeats, seed):
    """Reorder inside book, season, month, 10-point opener bands, never by target."""
    keys = [fold.book, fold.season, fold.date.dt.month, np.floor(fold.open_total / 10)]
    blocks = pd.factorize(pd.MultiIndex.from_arrays(keys))[0]
    rng = np.random.default_rng(seed)
    sort = np.argsort(blocks, kind='stable')
    orders = np.empty((repeats, len(fold)), dtype=int)
    orders[:, sort] = np.argsort(blocks + rng.random(orders.shape), axis=1)
    return blocks, orders


def paired_summary(d, gains):
    """Paired t intervals and p values with game date and calendar week clustering."""
    avg = gains.mean(axis=0)
    out = pd.DataFrame({'gain': avg})
    for key, group in [('day', d.date), ('week', d.date.dt.to_period('W'))]:
        cluster = (gains - avg).groupby(group.to_numpy()).sum()
        k = len(cluster)
        se = np.sqrt((cluster**2).sum() * k / (k - 1)) / len(d)
        half = t.ppf(.975, k - 1) * se
        out[key + '_n'] = k
        out[key + '_lo'] = avg - half
        out[key + '_hi'] = avg + half
        out[key + '_p'] = 2 * t.sf((avg / se.where(se > 0)).abs().fillna(0.), k - 1)
    return out


def fold_fit(d, x, year, pen):
    tr = d.season.lt(year).to_numpy()
    te = (d.season.eq(year) & d.source.eq('explicit')).to_numpy()
    assert d.season[tr].max() < year and not np.intersect1d(d.rowid[tr], d.rowid[te]).size
    mu = x[tr].mean()
    sd = x[tr].std().replace(0, 1)
    z = ((x - mu) / sd).clip(-5, 5).to_numpy()
    a, b = z[tr], z[te]
    y = d.move_actual[tr].to_numpy()
    fold = d[te].reset_index(drop=True)
    target = fold.move_actual.to_numpy()
    def fit(train, test):
        model = Ridge(alpha=pen * len(train)).fit(train, y)
        return model, model.predict(test)
    model, pred = fit(a, b)
    np.testing.assert_allclose(pred, fold.G, rtol=0, atol=1e-8)
    base, values = linear_shap(a, b, model)
    phi = pd.DataFrame(values, columns=x.columns)
    parts = split_open(x[te], mu, sd, model.coef_, model.intercept_)
    np.testing.assert_allclose(parts.reference + parts.line + parts.basket, pred, atol=1e-9)
    group = pd.DataFrame({k: phi[v].sum(axis=1) for k, v in GROUPS.items()})
    np.testing.assert_allclose(base + group.sum(axis=1), pred, atol=1e-9)
    coef = pd.DataFrame({'feature': x.columns, 'season': year, 'trained_to': d.season[tr].max(),
                         'n_train': len(a), 'alpha': pen, 'train_mean': mu, 'train_sd': sd,
                         'beta_std': model.coef_, 'baseline': base, 'intercept': model.intercept_})
    coef['group'] = coef.feature.map({v: k for k, cols in GROUPS.items() for v in cols})
    coef['clip_rate'] = (np.abs(b) >= 5).mean(axis=0)
    ix = lambda cols: x.columns.isin(cols)
    def subset(mask):
        return fit(a[:, mask], b[:, mask])[1]
    err = lambda p: np.abs(p - target)
    loss = err(pred)
    opener = subset(ix(['opener']))
    core = x.columns[:x.columns.get_loc('simple_gap') + 1]
    core_fit = subset(ix(core))
    gains = {'compare/G_vs_hold': abs(target) - loss,
             'compare/G_vs_opener': err(opener) - loss,
             'compare/G_vs_archived_F': err(fold.F.to_numpy()) - loss,
             'compare/G_vs_core': err(core_fit) - loss,
             'compare/opener_vs_hold': abs(target) - err(opener)}
    fold['opener_fit'] = opener
    drop = {**GROUPS, 'six': SIX, 'all_line_terms': list(SLOPE),
            'tempo_and_gaps': GROUPS['tempo'] + GROUPS['gaps'],
            'adjusted_and_gaps': GROUPS['adjusted'] + GROUPS['gaps'],
            'environment_and_gaps': GROUPS['environment'] + GROUPS['gaps'],
            'defense_with_ft': GROUPS['defense'] + ['allow_ft', 'box_def_ftr'],
            'defense_with_allowed': GROUPS['defense'] + ['allowed', 'box_def', 'box_interaction', 'box_eff_gap'],
            **{k: v for k, v in EXTRA.items() if k != 'v3_form'}}
    # One-at-a-time refits use the same normal equations as centered ridge.
    # Factorize once and use the constrained solution with one coefficient zero.
    center = a.mean(axis=0)
    ac = a - center
    precision = np.linalg.inv(ac.T @ ac + np.eye(a.shape[1]) * model.alpha)
    change = ((b - center) @ precision) * (model.coef_ / precision.diagonal())
    for j, feature in enumerate(x):
        omit = pred - change[:, j]
        if feature in ('opener', 'box_ewm_pace', 'box_def_to'):
            np.testing.assert_allclose(omit, subset(~ix([feature])), atol=1e-9, rtol=0)
        gains['single/' + feature] = err(omit) - loss
    for k, cols in drop.items():
        gains['drop/' + k] = err(subset(~ix(cols))) - loss
    for k, cols in {**{k: GROUPS[k] for k in FOCUS}, 'six': SIX}.items():
        gains['add_to_line/' + k] = err(opener) - err(subset(ix(cols + ['opener'])))
    for k, cols in EXTRA.items():
        gains['add_to_core/' + k] = err(core_fit) - err(subset(ix(cols + list(core))))
    extra_coefs = []
    for key in FOCUS:
        for mod in ('opener', MODERATORS[key]):
            cols = GROUPS[key]
            product = z[:, ix(cols)] * z[:, ix([mod])]
            std = product[tr].std(axis=0, ddof=1)
            w = np.clip((product - product[tr].mean(axis=0)) / np.where(std == 0, 1, std), -5, 5)
            interaction, enhanced = fit(np.c_[a, w[tr]], np.c_[b, w[te]])
            gains[f'interaction/{key}_x_{mod}'] = loss - err(enhanced)
            for name, beta in zip(x.columns[ix(cols)], interaction.coef_[-len(cols):]):
                extra_coefs.append(dict(season=year, group=key, moderator=mod, feature=name, beta_std=beta))
    blocks, orders = permutations(fold, REPEATS, year + 4777)
    repeat = {}
    for k, cols in {**{k: v for k, v in GROUPS.items() if k not in ('opener', 'gaps')},
                    'all_line_terms': list(SLOPE), 'six': SIX}.items():
        avg, draws = conditional_permutation(a, b, target, pred, model, ix(cols), blocks, orders)
        gains['permute/' + k] = avg
        repeat[k] = draws
    fold['can_permute'] = np.bincount(blocks)[blocks] > 1
    fold['shap_base'] = base
    return (fold, phi, group, parts, coef, pd.DataFrame(extra_coefs), pd.DataFrame(gains),
            pd.DataFrame(repeat).assign(season=year))


def slices(d):
    yield 'all', 'all', d.index
    for (book, year), labels in d.groupby(['book', 'season']).groups.items():
        yield book, year, labels
    for year, labels in d.groupby('season').groups.items():
        yield 'all', year, labels
    for book, labels in d.groupby('book').groups.items():
        yield book, 'all', labels


def aggregate(d, phi, group, parts, coef, extra_coefs, gains, repeat):
    by_name = coef.groupby('feature').group.first().to_dict()
    feature_out, group_out, summaries, outcomes, detail = [], [], [], [], []
    for book, year, idx in slices(d):
        sub = d.loc[idx]
        meta = dict(book=book, season=year, n=len(idx), games=sub.rowid.nunique())
        stats = paired_summary(sub, gains.loc[idx])
        stats['method'], stats['term'] = stats.index.str.split('/', expand=True).to_frame(index=False).values.T
        stats['family'] = np.where(stats.method.eq('single'), 'individual', 'group')
        stats['holm_week'] = np.nan
        stats['holm_day'] = np.nan
        if book == year == 'all':
            for unit in ('week', 'day'):
                stats['holm_' + unit] = stats.groupby('family')[unit + '_p'].transform(holm)
        else:
            stats.drop(columns=['week_p', 'day_p'], inplace=True)
        summaries.append(stats.assign(**meta))
        for frame, out, name in [(phi, feature_out, 'feature'), (group, group_out, 'group')]:
            v = frame.loc[idx]
            summary = pd.DataFrame({'signed': v.mean(), 'mean_abs': v.abs().mean(),
                                    'sd': v.std(), 'p10': v.quantile(.1), 'p90': v.quantile(.9)})
            summary[name] = summary.index
            if name == 'feature':
                summary['group'] = summary.index.map(by_name)
            out.append(summary.assign(**meta))
        y = sub.move_actual
        for label, mask in {'all': y.notna(), 'up': y.gt(0), 'down': y.lt(0),
                            'flat': y.eq(0), 'large': y.abs().ge(2), 'large_up': y.ge(2),
                            'large_down': y.le(-2), 'small_change': (y.ne(0) & y.abs().lt(2)),
                            'forecast_up': sub.G.ge(1), 'forecast_down': sub.G.le(-1)}.items():
            ids = y[mask].index
            if not len(ids):
                continue
            a = d.loc[ids]
            p = parts.loc[ids]
            result = dict(book=book, season=year, outcome=label, n=len(ids), games=a.rowid.nunique(),
                          mean_move=a.move_actual.mean(), mean_pred=a.G.mean(),
                          mean_abs_pred=a.G.abs().mean(), mae=(a.G - a.move_actual).abs().mean(),
                          mean_base=a.shap_base.mean(), mean_line=p.line.mean(), mean_basket=p.basket.mean(),
                          mean_reference=p.reference.mean(), line_abs=p.line.abs().mean(),
                          basket_abs=p.basket.abs().mean(), one_more_point=p.one_more_point.mean(),
                          can_permute=a.can_permute.mean(), gain_vs_line=gains.loc[ids, 'compare/G_vs_opener'].mean(),
                          gain_vs_hold=gains.loc[ids, 'compare/G_vs_hold'].mean())
            outcomes.append(result)
            v = group.loc[ids]
            split = pd.DataFrame({'signed': v.mean(), 'mean_abs': v.abs().mean(),
                                  'drop_gain': [gains.loc[ids, 'drop/' + k].mean() for k in v]})
            detail.append(split.assign(group=split.index, book=book, season=year, n=len(ids), outcome=label))
    for name, tab in [('coefficients', coef), ('interactions', extra_coefs),
                      ('features', pd.concat(feature_out)), ('groups', pd.concat(group_out)),
                      ('tests', pd.concat(summaries)), ('outcomes', pd.DataFrame(outcomes)),
                      ('outcome_groups', pd.concat(detail))]:
        tab.to_csv(DEST / f'{name}.csv', index=False)
    stats = repeat.groupby('season').agg(['mean', 'std'])
    stats.columns = ['_'.join(c) for c in stats]
    stats.to_csv(DEST / 'permutation_draws.csv')


def run():
    DEST.mkdir(exist_ok=True, parents=True)
    d = panel()
    archived = pd.read_parquet(OUT / 'candidates.parquet')
    keys = ['rowid', 'season', 'book', 'date', 'source', 'move_actual', 'open_total']
    pd.testing.assert_frame_equal(d[keys], archived[keys])
    d[['F', 'G']] = archived[['F', 'G']]
    x = features(d)
    validate_groups(x.columns)
    alphas = pd.read_csv(SRC / 'choices.csv').set_index('year').alpha
    rows = []
    for year in sorted(d.loc[d.source.eq('explicit'), 'season'].unique()):
        rows.append(fold_fit(d, x, year, alphas.loc[year]))
    aggregate(*(pd.concat(items, ignore_index=True) for items in zip(*rows)))


if __name__ == '__main__':
    run()
