import numpy as np
import pandas as pd
import pytest
from .team_check import replay
from .erosion import evaluate


def test_future_labels_and_blackout():
    q=pd.DataFrame(dict(date=pd.date_range('2023-01-02',periods=60),G=np.zeros(60),
                       move_actual=np.ones(60),team1=['x']*60,team2=['y']*60,rowid=np.arange(60)))
    a=replay(q,draws=3)
    q.loc[21:,'move_actual']=-10
    b=replay(q,draws=3)
    for x,y in zip(a,b):
        np.testing.assert_allclose(x[:35],y[:35])
    assert a[1][35]!=b[1][35]
    with pytest.raises(ValueError):
        replay(q,embargo=0)


def test_push_both_sides_and_exact_threshold():
    d=pd.DataFrame(dict(G=[1,-1],open_total=[143.5,143.5],total=[144,143],
                  open_over=[-110,-105],open_under=[-120,110],close_total=[145,142],
                  date=pd.to_datetime(['2026-01-02','2026-01-03'])))
    assert evaluate(d,0)['roi']==pytest.approx((100/110+1.1)/2)
    assert evaluate(d,.5)['pushes']==2
    assert evaluate(d,1)['roi']==-1
    assert evaluate(d,1)['clv']==.5
    with pytest.raises(ValueError):
        evaluate(d,-.5)


def test_expected_count_and_ties():
    from .matched import select
    d=pd.DataFrame(dict(date=pd.to_datetime(['2026-01-05']*3+['2026-01-12']*2),
                        G=[1.1,.5,.7,.1,.2],team=[-.1,-1,1,3,3]))
    g,t=select(d)
    assert list(t)==[False,True,False,False,False]


def test_read_only_probe(tmp_path,monkeypatch):
    from .collector.preflight import inspect,lock_status
    import os,json
    from datetime import datetime,timezone
    monkeypatch.setenv('PROPLINE_API_KEY','unit-test-never-echo')
    now=datetime(2026,12,20,0,0,tzinfo=timezone.utc)
    assert not inspect(tmp_path,now)['recent'] and not list(tmp_path.iterdir())
    (tmp_path/'quote_polls.txt').write_text('2026-12-19T23:58:00Z\n')
    lock=tmp_path/'collector.lock'
    lock.touch()
    st=lock.stat()
    locks=tmp_path/'table'
    locks.write_text(f'1: FLOCK ADVISORY WRITE 3 {os.major(st.st_dev):x}:{os.minor(st.st_dev):x}:{st.st_ino} 0 EOF')
    assert lock_status(lock,locks)=='held_here'
    result=inspect(tmp_path,now)
    assert result['recent'] and not result['activation']
    assert 'unit-test-never-echo' not in json.dumps(result)

