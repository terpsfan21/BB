"""Precompute all strike-independent movement terms before the market arrives."""
import json
from datetime import datetime
import numpy as np,pandas as pd
from .study import O,matrix,base_mask,fit_grid,GRID,apply_head
SLOPE={'opener':1.,'pace_adjusted_gap':1.,'simple_gap':-1.}

def prepare(model,basket,asof):
    """basket carries only trusted premarket variables, including the simple pace 'pre'."""
    z=pd.Timestamp(asof)
    if z.tzinfo is None:raise ValueError('timezone required')
    if any(k in basket for k in SLOPE):raise ValueError('provide premarket data only')
    shift={'opener':0.,'pace_adjusted_gap':-basket['league_total']-2.05*basket['tempo']-.69*basket['efficiency'],
           'simple_gap':basket['pre']}
    base=model['intercept']
    terms=[]
    for k,mu,sd,beta in zip(model['features'],model['mean'],model['sd'],model['coef']):
        if k in SLOPE:
            terms.append([SLOPE[k]/sd,(shift[k]-mu)/sd,beta])
        else:base+=beta*np.clip((basket[k]-mu)/sd,-5.,5.)
    if not np.isfinite(base) or not np.isfinite(terms).all():raise ValueError('missing features')
    return dict(asof=z.isoformat(),offset=float(base),terms=terms)

def reprice(curve,observed,opening):
    stamp=pd.Timestamp(observed)
    if stamp.tzinfo is None or pd.Timestamp(curve['asof'])>=stamp:
        raise ValueError('inputs must strictly precede quote')
    if not 80<=opening<=250:raise ValueError('opening total outside model domain')
    move=curve['offset']+sum(b*np.clip(k*opening+c,-5.,5.) for k,c,b in curve['terms'])
    return dict(expected_movement=float(move),estimated_close=float(opening+move))

def build():
    s=pd.read_parquet(O/'base.parquet')
    x=pd.concat([matrix(s),matrix(s,'extra')],axis=1)
    t=base_mask(s)
    p=pd.read_csv(O/'choices.csv').iloc[-1].alpha
    m=fit_grid(x[t],s.move_actual[t])[GRID.index(p)]
    (O/'expanded.json').write_text(json.dumps(m,indent=1))
    frame=pd.read_parquet(O/'x.parquet').iloc[s.rowid].set_axis(s.index)
    frame=pd.concat([frame,matrix(s,'extra')],axis=1)
    check=x[t].iloc[::103]
    expected=apply_head(m,check)
    results=[]
    # Synthetic clocks only test ordering. They never assign a receipt to the archive.
    for i in check.index:
        c=prepare(m,frame.loc[i],'2000-01-01T00:00Z')
        results.append(reprice(c,'2000-01-01T00:01Z',s.open_total.loc[i])['expected_movement'])
    np.testing.assert_allclose(expected,results,atol=1e-9)
    print('Repricing equivalence',len(results),'maximum error',np.max(np.abs(expected-results)))
if __name__=='__main__':build()
