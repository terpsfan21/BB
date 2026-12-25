"""Frozen V5 shadow rule. Needs only numpy and the standard library.

    from research_v5.study.scorer import load
    score = load('work5/v5_frozen.json')
    score(v3=1.4, v4=1.9, context={'quote': {...}, 'state': {...}})

movement   mean of the V3 and V4 forecasts of close minus open
qualifies  True only when V3 and V4 are each at least one point and point the same way

Zero-stake research shadow. `qualifies` is not a recommendation to bet.
"""
import hashlib
import json
from numbers import Real
from pathlib import Path
import numpy as np

SCHEMA = 'opening-totals-v5-shadow'
DEFAULT = Path(__file__).resolve().parents[2]/'work5'/'v5_frozen.json'


def digest(model):
    """SHA-256 of the model without its own hash field, in canonical JSON."""
    body = {k: v for k, v in model.items() if k != 'sha256'}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _number(value, name, low, high):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (Real, np.number)):
        raise ValueError(f'{name} is missing or not a number')
    value = float(value)
    if not np.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{name} is outside its valid range')
    return value


def _price(value, name):
    value = _number(value, name, -100000, 100000)
    if abs(value) < 100:
        raise ValueError(f'{name} is not an American price')
    return value


def read_model(path=DEFAULT, expected_sha256=None):
    try:
        model = json.loads(Path(path).read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f'cannot read the frozen V5 file: {e}') from e
    if not isinstance(model, dict) or model.get('schema') != SCHEMA:
        raise ValueError('not a frozen V5 file')
    if not isinstance(model.get('version'), str) or not model['version']:
        raise ValueError('frozen V5 file has no version')
    actual = digest(model)
    if model.get('sha256') != actual or (expected_sha256 and expected_sha256 != actual):
        raise ValueError('frozen V5 file failed its sha256 check')
    p = model.get('parameters')
    if not isinstance(p, dict):
        raise ValueError('frozen V5 file has no parameters')
    w = [_number(p.get(k), k, 0, 1) for k in ('weight_v3', 'weight_v4')]
    if abs(sum(w)-1) > 1e-12 or p.get('require_same_direction') is not True:
        raise ValueError('frozen V5 parameters are inconsistent')
    _number(p.get('min_abs_each'), 'min_abs_each', 0, 25)
    _number(p.get('max_abs_input'), 'max_abs_input', 1, 100)
    return model


def _score(v3, v4, context, model):
    p = model['parameters']
    limit = p['max_abs_input']
    a, b = _number(v3, 'v3', -limit, limit), _number(v4, 'v4', -limit, limit)
    if not isinstance(context, dict):
        raise ValueError('context must be a dict')
    quote, state = context.get('quote'), context.get('state')
    if not isinstance(quote, dict):
        raise ValueError('context has no quote')
    if not isinstance(state, dict) or not state:
        raise ValueError('context has no pregame state')
    point = _number(quote.get('point'), 'quote point', 80, 250)
    price = {1: _price(quote.get('price1'), 'over price'), -1: _price(quote.get('price2'), 'under price')}
    movement = p['weight_v3']*a+p['weight_v4']*b
    q3, q4 = abs(a) >= p['min_abs_each'], abs(b) >= p['min_abs_each']
    same = a*b > 0
    side = int(np.sign(movement))
    group = ('both_same_direction' if q3 and q4 and same else 'both_opposite_directions' if q3 and q4
             else 'v3_only' if q3 else 'v4_only' if q4 else 'neither')
    return {'movement': float(movement), 'qualifies': bool(q3 and q4 and same),
            'version': model['version'], 'model_sha256': model['sha256'],
            'side': {1: 'over', -1: 'under', 0: 'none'}[side], 'expected_close': float(point+movement),
            'side_price': price.get(side), 'v3': a, 'v4': b, 'same_direction': bool(same),
            'v3_qualifies': bool(q3), 'v4_qualifies': bool(q4), 'agreement_group': group,
            'model_gap': float(abs(a-b)),
            # Before V4 has trailing results it equals V3, so agreement carries no extra information.
            'v4_identical_to_v3': bool(abs(a-b) < 1e-9), 'stake_units': 0}


def load(path=DEFAULT, expected_sha256=None):
    """Verify the frozen file once and return callable(v3, v4, context) -> dict."""
    model = read_model(path, expected_sha256)

    def score(v3, v4, context):
        return _score(v3, v4, context, model)
    score.version, score.sha256 = model['version'], model['sha256']
    return score


def predict_v5(v3, v4, context, path=DEFAULT):
    """One-off form. Re-reads and re-verifies the file on every call."""
    return load(path)(v3, v4, context)
