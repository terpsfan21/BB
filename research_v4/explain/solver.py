"""Numerical comparison of the legacy JSON fit and G. No evaluation of outcomes."""
import json
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from research_v2.estimator import apply_head, fit_grid, GRID
from research_v4.models import panel, features, SRC
from .study import DEST


def run():
    d = panel()
    x = features(d)
    pen = pd.read_csv(SRC / 'choices.csv').set_index('year').alpha
    rows = []
    for yr in [2024, 2025, 2026, 2027]:
        train = d.season.lt(yr)
        probe = d.season.eq(yr) if yr < 2027 else train
        z = ((x - x[train].mean()) / x[train].std().replace(0, 1)).clip(-5, 5)
        y = d.move_actual[train]
        a = pen.loc[yr]
        legacy = fit_grid(x[train], y)[GRID.index(a)]
        v = apply_head(legacy, x[probe])
        if yr == 2027:
            stored = json.loads((SRC / 'expanded.json').read_text())
            np.testing.assert_allclose(v, apply_head(stored, x[probe]), atol=1e-9, rtol=0)
        g = Ridge(alpha=a * train.sum()).fit(z[train], y)
        p = g.predict(z[probe])
        rows.append(dict(fit_for=yr, trained_through=d.season[train].max(), n=probe.sum(),
                         probe='archive' if yr < 2027 else 'training inputs only',
                         max_coef_delta=abs(g.coef_ - legacy['coef']).max(),
                         mean_abs_difference=abs(v - p).mean(), max_abs_difference=abs(v - p).max(),
                         crossed_one=(np.sign(p) * (abs(p) >= 1) != np.sign(v) * (abs(v) >= 1)).sum()))
    DEST.mkdir(exist_ok=True, parents=True)
    pd.DataFrame(rows).to_csv(DEST / 'solver.csv', index=False)


if __name__ == '__main__':
    run()
