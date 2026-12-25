"""Receipt, feature-parity and fail-closed tests. Uses simulated clocks only."""
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pandas as pd
import pytest

from . import prepare_states, score_state
from .pricing import digest
from .replay import ASOF, OBS, OUT, make_example, reference


@pytest.fixture(scope='module')
def sample(tmp_path_factory):
    folder = tmp_path_factory.mktemp('pregame')
    g,schedule = make_example(folder)
    states = prepare_states(folder,ASOF,simulation=True)
    ready = {a['game_id']:a for a in states if a['status']=='ready'}
    assert len(states)==155 and len(ready)==132
    assert all(a['reason']=='missing team, identity or venue' for a in states if a['status']=='abstain')
    return folder,g,schedule,states,ready


def test_numerics(sample):
    folder,g,schedule,states,ready = sample
    z = reference(g,schedule,ready)
    assert len(z)==396 and z.filter(regex='error').max().max()<1e-9
    for state in ready.values():
        assert state['manifest_sha256']==digest(state['manifest'])
        assert state['cutoff']=='2026-02-03'
        assert all(a['rated']<=state['cutoff'] for a in state['ratings'])
        assert len(state['curve']['terms'])==3
        assert not {'opener','simple_gap','pace_adjusted_gap'} & state['basketball'].keys()


def test_score_clocks_and_corruption(sample):
    folder,g,schedule,states,ready = sample
    a = next(iter(ready.values()))
    score_state(a,OBS,145.5,simulation=True)
    for time in ('2026-02-06T14:01',ASOF,'2026-02-06T09:00-05:00',a['tip_utc'],'2027-02-01T00:00Z'):
        with pytest.raises(ValueError):
            score_state(a,time,145.5,simulation=True)
    for strike in (None,'145.5',True,79.99,251,float('nan'),float('inf')):
        with pytest.raises(ValueError):
            score_state(a,OBS,strike,simulation=True)
    with pytest.raises(ValueError):
        score_state(a,OBS,145.5)
    for changed in (dict(a,team1='Side'),dict(a,curve=dict(a['curve'],offset=0)),
                    next(x for x in states if x['status']=='abstain')):
        with pytest.raises(ValueError):
            score_state(changed,OBS,145.5,simulation=True)


def test_receipt_or_simulation_gate(sample):
    folder=sample[0]
    with pytest.raises(ValueError):
        prepare_states(folder,'2026-02-06T14:00:00')
    for ts,sim in [(ASOF,False),('2026-02-06T13:44:59Z',True)]:
        assert all(a['status']=='abstain' for a in prepare_states(folder,ts,simulation=sim))


@pytest.mark.parametrize('kind,reason',[
    ('bytes','hash mismatch'),('missing','FileNotFoundError'),('naive','timezone required'),
    ('late','rows after receipt'),('final','before final'),('rating','ambiguous rating'),
    ('history','incomplete prior seasons'),('coverage','coverage gap'),('market','schema or count'),
    ('missing_clock','KeyError'),('overlap','training overlap')])
def test_bad_input(sample,tmp_path,kind,reason):
    root = tmp_path/'bundle'
    shutil.copytree(sample[0],root)
    path = root/'manifest.json'
    m = json.loads(path.read_text())
    if kind=='bytes':
        with (root/'boxes.parquet').open('ab') as f:
            f.write(b'tamper')
    elif kind=='missing':
        (root/'ratings.parquet').unlink()
    elif kind=='coverage':
        m['complete_through']='2026-02-02'
    elif kind=='missing_clock':
        m['files']['history'].pop('received_utc')
    elif kind=='overlap':
        m['simulation']=False
    else:
        key = {'rating':'ratings','history':'history','market':'schedule'}.get(kind,'boxes')
        file = root/(key+'.parquet')
        df = pd.read_parquet(file)
        if kind=='naive':
            df.loc[0,'received_utc']='2026-02-06T12:00:00'
        elif kind=='late':
            df.loc[0,'received_utc']='2026-02-07T12:00:00Z'
        elif kind=='final':
            df.loc[0,'final_utc']='2026-02-06T12:00:00Z'
        elif kind=='market':
            df['opening']=145.5
        elif kind=='history':
            df=df.iloc[1:]
        else:
            df=pd.concat([df,df.iloc[:1]])
        df.to_parquet(file,index=False)
        m['files'][key].update(sha256=sha256(file.read_bytes()).hexdigest(),rows=len(df))
    path.write_text(json.dumps(m))
    states = prepare_states(root,ASOF,simulation=kind!='overlap')
    assert states and all(x['status']=='abstain' and reason in x['reason'] for x in states),states[0]
