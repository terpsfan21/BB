import numpy as np
import pandas as pd
from .data import rating_features,BOX
from .study import base_mask

def fixture():
    s=pd.DataFrame(dict(season=[2024]*6,team1=['a']*6,team2=['b']*6,
          neutral=[0]*6,muid=list('abcdef'),overtimes=[0]*6,
          date=pd.date_range('2023-11-01',periods=6)))
    for i in [1,2]:
        s[f't{i}_tm_asof']=s.date-pd.Timedelta(days=1)
        for k,v in [('adjt',70.),('adjoe',104.),('adjde',103.)]:
            s[f't{i}_tm_{k}']=v
        for k,v in zip(BOX,[25,55,8,20,12,20,10,23,14,8,3,12,15,70]):
            s[f't{i}_{k}']=v
    return s

def test_early_embargo():
    g=fixture()
    old=rating_features(g,4)
    # At D=Nov 6 the last usable box is Nov 2. Nov 3 ratings have Nov 2 vintage.
    g.loc[2:,'t1_pts']=200
    g.loc[3:,'t1_tm_adjoe']=222
    g['close_total']=-999
    g['total']=-999
    pd.testing.assert_frame_equal(old,rating_features(g,4))
    g.loc[2,'t1_tm_adjoe']=120
    assert not np.allclose(old.iloc[-1],rating_features(g,4).iloc[-1])

def test_separate_labels():
    d=pd.DataFrame(dict(source=['mixed','explicit','last_only','independent_schedule']))
    assert base_mask(d).tolist()==[True,True,False,False]

def test_precomputed_time():
    from .curve import reprice
    import pytest
    c=dict(offset=.1,terms=[],asof='2026-12-20T00:00Z')
    assert reprice(c,'2026-12-20T00:01Z',150)['estimated_close']==150.1
    with pytest.raises(ValueError):reprice(c,c['asof'],150)
