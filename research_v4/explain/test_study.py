import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import Ridge

from .study import (GROUPS, linear_shap, paired_summary, permutations, split_open,
                    validate_groups, conditional_permutation)


def test_group_partition_has_no_aliases_or_omissions():
    names = sum(GROUPS.values(), [])
    validate_groups(names)
    for broken in (names[:-1], names + names[:1], names + ['unclassified']):
        with pytest.raises(ValueError):
            validate_groups(broken)


def test_linear_shap_uses_actual_clipped_background():
    train = np.array([[0., .5], [2., 3.], [5., -1.]])
    test = np.array([[1., -1.], [3., 2.]])
    model = Ridge(alpha=.02).fit(train, [1., -2., .3])
    base, terms = linear_shap(train, test, model)
    np.testing.assert_allclose(base, model.predict(train).mean())
    np.testing.assert_allclose(terms.sum(1) + base, model.predict(test))


def test_split_reprices_both_gaps_even_at_clip_boundary():
    raw = pd.DataFrame({'opener': [149., 153.], 'simple_gap': [1., -7.],
                        'pace_adjusted_gap': [-3., 11.], 'pace': [2., 0.]})
    mu = pd.Series([150., 0., 0., 0.], index=raw.columns)
    sd = pd.Series(1., index=mu.index)
    coef = np.array([2., 3., 4., 1.])
    parts = split_open(raw, mu, sd, coef, 1.)
    # +1 point shifts opener, simple gap and pace gap by +1, -1, +1.
    # The second row has both derived gaps clipped.
    np.testing.assert_allclose(parts.one_more_point, [3., 2.])
    np.testing.assert_allclose(parts.reference + parts.line + parts.basket,
                               1. + (raw - mu).clip(-5, 5).to_numpy() @ coef)
    np.testing.assert_allclose(parts.line.iloc[0], -3.)


def test_permutation_never_crosses_context_or_needs_outcomes():
    f = pd.DataFrame(dict(book=['A'] * 5 + ['B'], season=[2024] * 4 + [2025, 2024],
                          date=pd.to_datetime(['2024-11-01', '2024-11-03', '2024-12-01',
                                               '2024-11-09', '2025-11-01', '2024-11-01']),
                          open_total=[149., 142., 142., 150., 149., 149.]))
    blocks, orders = permutations(f, 64, 441)
    assert (orders[:, 0] == 1).any()
    np.testing.assert_array_equal(np.sort(orders), np.tile(np.arange(6), (64, 1)))
    np.testing.assert_array_equal(orders[:, 2:], np.tile(np.arange(2, 6), (64, 1)))
    x = np.arange(12.).reshape(6, 2)
    model = Ridge(alpha=1).fit(x, np.arange(6.))
    p = model.predict(x)
    loss, _ = conditional_permutation(x, x, p, p, model, np.array([True, False]), blocks, orders)
    np.testing.assert_allclose(loss[2:], 0., atol=1e-12)
    assert loss[0] > 0


def test_clustered_pairing_keeps_repeated_books_together():
    dates = pd.date_range('2024-12-01', periods=9, freq='7D')
    d = pd.DataFrame({'date': dates})
    x = pd.DataFrame({'x': np.arange(len(d))})
    original = paired_summary(d, x)
    repeated = paired_summary(pd.concat([d, d]), pd.concat([x, x]))
    pd.testing.assert_frame_equal(original, repeated)
