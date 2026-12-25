"""Write the pre-registered V5 shadow rule once. Later runs may only confirm it."""
import json
import numpy as np
from .candidates import WGRID
from .data import OUT
from .scorer import SCHEMA, digest, read_model

PATH = OUT/'v5_frozen.json'


def content(d):
    err = np.abs(d.V3.to_numpy()[:, None]*WGRID+d.V4.to_numpy()[:, None]*(1-WGRID)-d.move_actual.to_numpy()[:, None])
    return dict(
        schema=SCHEMA, version='v5-shadow-1.0.1', registered='2026-12-25', status='exploratory zero-stake shadow',
        formula='movement = 0.5*v3 + 0.5*v4; qualifies = (|v3| >= 1) and (|v4| >= 1) and sign(v3) == sign(v4)',
        parameters=dict(weight_v3=.5, weight_v4=.5, min_abs_each=1.0, require_same_direction=True, max_abs_input=25.0),
        parameter_origin='Constants chosen for simplicity. None is fitted, so no training data enter the rule itself.',
        inputs=dict(v3='pinned V3 expanded ridge forecast of close minus open, trained through season 2026',
                    v4='V4 weekly recalibration plus team residual effects: same book, same season, at most 1,100 '
                       'records dated before Monday minus seven days'),
        not_used_for_scoring=dict(
            weight_on_v3_with_lowest_error_2018_to_2026=float(WGRID[err.sum(0).argmin()]),
            rows_through_season_2026=len(d)),
        evaluation_plan=dict(
            unit='first valid opening quote per game and book, one Monday week as the resampling block',
            primary='mean signed closing-line value of the N qualifying picks minus that of the N largest V4 '
                    'forecasts, and separately the N largest V3 forecasts, of the same book and season, ranked '
                    'once after the season ends (two tests, Holm corrected)',
            why='comparing with the leftover V3 or V4 picks mostly measures stricter selection, so it is secondary',
            secondary=['closing-line value against all V3 picks and all V4 picks',
                       'absolute error of open + movement against V3, V4 and an unchanged opener, all graded games',
                       'ROI at the listed price, descriptive only'],
            sensitivity='repeat without games where v4_identical_to_v3 is true',
            rules=['no parameter change during the season', 'no early stop on results', 'report missing closes first',
                   'one season is expected to be inconclusive', 'zero stake']))


def run(d):
    c = json.loads(json.dumps(content(d)))
    c['sha256'] = digest(c)
    if PATH.exists():
        old = read_model(PATH)
        if old != c:
            raise RuntimeError('v5_frozen.json differs from the registered rule; register a new version instead')
    else:
        PATH.write_text(json.dumps(c, indent=1)+'\n')
    return read_model(PATH)
