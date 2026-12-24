"""Synthetic clock and isolated disposable files only."""
import sqlite3
import pandas as pd
import pytest
from . import journal as j,desk

@pytest.fixture
def frozen(tmp_path,monkeypatch):
    monkeypatch.setattr(j,'BASE',tmp_path)
    monkeypatch.setattr(j,'now',lambda:j.START-j.timedelta(days=7))
    def register(key):
        cfg=dict(cohort=key,policy_sha256='1'*64,model_sha256='2'*64,custodian_receipt='3'*64,
                 min_coverage=.80,min_events=1000,primary_endpoint='opening_move_mae')
        return j.register(key,cfg)['manifest']
    sealed={key:register(key) for key in j.COHORTS}
    monkeypatch.setattr(j,'now',lambda:j.START+j.timedelta(seconds=8))
    return sealed

def sample():
    def at(sec):
        return (j.START+j.timedelta(seconds=sec)).isoformat()
    return dict(game_id='espn:123456789',tip=at(5000),decision=at(2),book='DraftKings',observed=at(1),
                updated=at(-20),status='open',total=140.5,over=-110,under=-110,asof=at(-5000),
                mu=141.5,sd=17,expected_move=.35,p_up=.55,p_flat=.14,p_down=.31,p_60=.25)

def test_status_only_and_no_replay(frozen):
    row=sample()
    head=j.append('v3',row,frozen['v3'])
    s=j.health('v3')
    assert s['head']==head and s['records']==1 and s['quotes']==1 and s['forecasts']==1
    assert set(s).intersection(j.KEYS|j.OPENING)=={'status'} and s['status']=='sealed'
    assert j.health('propline')['records']==0
    with pytest.raises(sqlite3.IntegrityError): j.append('v3',row,frozen['v3'])
    with pytest.raises(sqlite3.IntegrityError):
        with j.connect('v3','rw') as db: db.execute('delete from journal')
    with pytest.raises(ValueError): j.health('v2')
    with pytest.raises(ValueError): j.append('propline',row,frozen['v3'])
    with pytest.raises(ValueError): j.append('propline',dict(row,book='Pinnacle'),frozen['propline'])

@pytest.mark.parametrize('change',[dict(p_60=1.4),dict(p_down=.18),dict(status='suspended'),
    dict(asof=sample()['observed']),dict(observed=sample()['tip']),dict(actual_final=150),dict(over=-98),
    dict(over=-300,under=-300),dict(updated='2027-11-01T04:45:00Z'),dict(tip='2028-04-15T04:00:00Z')])
def test_reject(frozen,change):
    with pytest.raises(ValueError): j.append('v3',dict(sample(),**change),frozen['v3'])
    assert j.health('v3')['records']==0

def test_missing_saved(frozen):
    row=dict(sample(),status='failed')
    for k in j.OPENING|{'observed','updated','total','over','under'}:row[k]=None
    j.append('propline',row,frozen['propline'])
    s=j.health('propline')
    assert (s['records'],s['quotes'],s['forecasts'])==(1,0,1)

def test_speed_optional(tmp_path,monkeypatch):
    monkeypatch.setattr(desk,'WORK',tmp_path)
    assert desk.load_speed()=={}
    speed=tmp_path/'speed'
    speed.mkdir()
    p=speed/'predictions.csv'
    row=pd.Series(dict(espn_id=123456789,decision=pd.Timestamp('2026-12-10T09:45:00Z'),
                       point=140.5,V3B=141.12,asof=pd.Timestamp('2026-12-09T05:00:00Z')))
    assert 'Expected change +0.62' in desk.forecast(row,{})
    d=dict(espn_id=row.espn_id,observed=row.decision,opening=140.5,pre_model=141.5,asof=row['asof'],
           expected_move=.35,p_up=.55,p_flat=.14,p_down=.31,p_60=.25)
    pd.DataFrame([d]).to_csv(p,index=False)
    a=desk.load_speed()
    assert 'Forecast close 140.85' in desk.forecast(row,a)
    row['decision']-=pd.Timedelta('1min')
    assert 'Forecast close 140.85' not in desk.forecast(row,a)
    pd.DataFrame([d,d]).to_csv(p,index=False)
    with pytest.raises(ValueError):desk.load_speed()
    pd.DataFrame([dict(d,observed='2027-01-01T05:00Z')]).to_csv(p,index=False)
    with pytest.raises(ValueError):desk.load_speed()
