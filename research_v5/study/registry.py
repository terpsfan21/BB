"""Experiment registry. Results are read from the rebuilt tables, never typed in."""
import pandas as pd
from pathlib import Path

DK, ESPN = 'DraftKings', 'ESPN BET'
SEEN = 'seasons already inspected by V3/V4'


def run(gate, agreement, atests, comparison, ctests, matched, dist, dates, shuffle):
    g = lambda m, y, c: gate[(gate.book == DK) & (gate.model == m) & (gate.season == y)][c].iloc[0]

    def cell(book, season, model, col, t):
        q = comparison[(comparison.book == book) & (comparison.season == season) & (comparison.model == model)
                       & (comparison.threshold == t)]
        return q[col].iloc[0]

    def test(tab, **k):
        q = tab
        for a, b in k.items():
            q = q[q[a] == b]
        assert len(q) == 1, k
        return q.iloc[0]

    def show(r, unit='', scale=1):
        return f'{scale*r["diff"]:+.3f}{unit} [{scale*r["lo"]:+.3f}, {scale*r["hi"]:+.3f}]'
    rows = []

    def add(i, question, data, seasons, method, parameters, result, status, n):
        rows.append(dict(id=i, question=question, data=data, seasons=seasons, method=method, parameters=parameters,
                         result=result, status=status, n_variants=n))
    add('E00', 'Do the published V3 and V4 DraftKings numbers reproduce?', DK, '2024, 2026', 'Regrade with V4 grader',
        'threshold 1', '; '.join(f'{m} {y}: direction {g(m, y, "direction_accuracy"):.1%}, MAE {g(m, y, "mae"):.3f}, '
                                 f'ROI {g(m, y, "roi"):+.2%}, {g(m, y, "signals")} picks'
                                 for m in ('V3', 'V4') for y in (2024, 2026)), 'reproduced', 1)
    a = dict(book=DK, season='pooled')
    pick = lambda base, metric: test(atests, **a, comparison='as traded', baseline_rule=f'{base} >=1', metric=metric)
    add('E01', 'Do picks where both models reach 1 point beat all V3 picks and all V4 picks?', f'{DK}, {ESPN}',
        '2024-2026', 'Paired week-block bootstrap, within-season differences', 'both at least 1 point, same direction',
        '; '.join(f'vs {b} {m}: {show(pick(b, m))}' for b in ('V3', 'V4') for m in ('accuracy', 'clv', 'roi')),
        f'mixed; mostly selectivity; {SEEN}', 16)
    same = lambda b, m: test(atests, **a, comparison='matched to agreement count', baseline_rule=f'top {b}', metric=m)
    add('E02', 'Does agreement beat one model at the same number of picks?', f'{DK}, {ESPN}', '2024-2026',
        'Rank by forecast size within season (retrospective)', 'count fixed to the agreement picks',
        '; '.join(f'vs top {b} {m}: {show(same(b, m))}' for b in ('V3', 'V4') for m in ('accuracy', 'clv', 'roi')),
        f'no accuracy or CLV advantage; ROI gap over V4 not significant; {SEEN}', 4)
    sign = lambda b: test(atests, **a, comparison='direction agreement, same count', baseline_rule=f'largest {b}',
                          metric='accuracy')
    add('E03', 'Is the higher accuracy on same-direction games more than skipping weak forecasts?', f'{DK}, {ESPN}',
        '2024-2026', 'Same count, largest forecasts (retrospective)', 'any forecast size',
        '; '.join(f'vs largest {b} accuracy: {show(sign(b))}' for b in ('V3', 'V4')), f'not beyond V4; {SEEN}', 2)
    names = dict(zip(comparison.model, comparison.name))
    for j, m in enumerate([m for m in names if m.startswith('V5')], 4):
        t = lambda b, c, k: test(ctests, **a, model=m, baseline=b, metric=c, threshold=k)
        flat = 'same point forecast as its parent; ' if m in ('V5C', 'V5D', 'V5E', 'V5I') else ''
        add(f'E{j:02d}', f'{m}: {names[m]}', f'{DK}, {ESPN}; earlier mixed seasons for tuning', '2018-2021, 2024-2026',
            'Walk-forward, Monday refit, 7-day embargo', 'see candidates.py' if m == 'V5A' else 'see candidates.py; written down before scoring, not revised',
            f'{flat}{DK} pooled MAE {cell(DK, "pooled", m, "mae", 0):.3f} (gain vs V3 {show(t("V3", "mae", 0))}, '
            f'vs V4 {show(t("V4", "mae", 0))}); at 1 point ROI {cell(DK, "pooled", m, "roi", 1):+.1%} on '
            f'{cell(DK, "pooled", m, "n", 1)} picks; {ESPN} pooled MAE {cell(ESPN, "pooled", m, "mae", 0):.3f}',
            ('registered as zero-stake shadow point model' if m == 'V5A' else
             'its 1-point pick rule is the registered shadow filter' if m == 'V5M' else 'not selected')+f'; {SEEN}', 1)
    d = dist[dist.model == 'V5J']
    add('E17', 'Does the V5J distribution score better than a trailing average with no forecast?', f'{DK}, {ESPN}',
        '2024-2026', 'CRPS, log loss, calibration', 'kernel over the V5A forecast',
        '; '.join(f'{r.book} {r.season}: CRPS {r.crps:.3f}, gain vs trailing average {r.crps_gain_vs_climatology:+.3f} '
                  f'[{r.crps_gain_vs_climatology_lo:+.3f}, {r.crps_gain_vs_climatology_hi:+.3f}], vs V4 table '
                  f'{r.crps_gain_vs_V4_table:+.3f}' for r in d.itertuples()), f'diagnostic only; {SEEN}', 3)
    worst = shuffle[shuffle.null == 'week average removed']
    add('E18', 'Is there leakage?', f'{DK}, {ESPN}', '2024-2026', 'Date assertions, altered future, shuffled target',
        f'{int(worst.shuffles.max())} within-week shuffles, with and without the weekly average',
        f'{int(dates.weeks_checked.max())} book-weeks with no late label; largest change to an earlier forecast '
        f'{dates.largest_change_before.max():.0e}; mean shuffled balanced accuracy '
        f'{worst.balanced_shuffled.mean():.3f} (range {worst.balanced_shuffled.min():.3f} to '
        f'{worst.balanced_shuffled.max():.3f}), weekly average removed', 'passed', 1)
    r = pd.DataFrame(rows)
    r.to_csv(Path(__file__).with_name('registry.csv'), index=False)
    return r
