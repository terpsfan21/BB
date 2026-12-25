"""No data access or weight fitting on the quote path."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
from numbers import Real

MODEL_SHA = '8d4b7faf29cdda10f53dd5eb7a16a2316eb4813c5f6623713387d404b04bc311'
PRE_SHA = '3d38c1344e1a42b06dd3c02cb269c701f6228cd9a6af6c59d5825232126579e9'
VERSION = 'v3-expanded-2026+d4.v4.1'


def stamp(value):
    if isinstance(value, datetime):
        z = value
    elif isinstance(value, str) and ('T' in value or ' ' in value):
        z = datetime.fromisoformat(value)
    else:
        raise ValueError('explicit datetime required')
    if z.utcoffset() is None:
        raise ValueError('timezone required')
    return z.astimezone(timezone.utc)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',',':'),
                             allow_nan=False).encode()).hexdigest()


def seal(record):
    record['state_sha256'] = digest({k:v for k,v in record.items() if k != 'state_sha256'})
    return record


def score_state(state, observed_utc, opening, *, simulation=False):
    """Require an intact matching artifact. Quote validity is separately enforced upstream."""
    try:
        if state['status'] != 'ready':
            raise ValueError('abstention')
        if type(simulation) is not bool or state['simulation'] is not simulation:
            raise ValueError('wrong clock domain')
        if state['state_sha256'] != digest({k:v for k,v in state.items() if k!='state_sha256'}):
            raise ValueError('state changed')
        if (state['model_sha256'] != MODEL_SHA or state['pre_model_sha256'] != PRE_SHA
                or state['model_version'] != VERSION or digest(state['manifest']) != state['manifest_sha256']
                or state['manifest']['simulation'] is not simulation
                or (not simulation and state['season'] <= 2026)):
            raise ValueError('unrecognized provenance')
        curve = state['curve']
        if curve['asof'] != state['asof'] or len(curve['terms']) != 3:
            raise ValueError('invalid curve')
        if not (stamp(state['last_receipt']) <= stamp(state['asof'])
                < stamp(observed_utc) < stamp(state['tip_utc'])):
            raise ValueError('require receipt <= asof < observed < tip')
        if isinstance(opening, bool) or not isinstance(opening, Real) or not 80 <= opening <= 250:
            raise ValueError('strike outside [80, 250]')
        # Scalar version of research_v3.openers.curve.reprice. Retain clipping per term.
        move = curve['offset'] + sum(b*min(max(k*float(opening)+c,-5.),5.)
                                     for k,c,b in curve['terms'])
        if not isfinite(move):
            raise ValueError('nonfinite score')
        return dict(expected_movement=float(move), estimated_close=float(opening+move))
    except (AttributeError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError('invalid state or quote') from exc
