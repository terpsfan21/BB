"""Write development-only aggregate evidence and invariant checks."""
from pathlib import Path
import hashlib,json
import pandas as pd,numpy as np
from .store import OUT,time,RAW
from .evaluate import holm
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    get=lambda name:pd.read_csv(OUT/(name+'.csv'))
    health=json.loads((OUT/'health.json').read_text())
    assert (health['all_quotes'],health['totals'],health['heartbeats'])==(1801483,635235,5060)
    flags=get('red/flags').set_index('espn_id')
    d=get('speed/predictions').set_index('espn_id')
    assert flags.index.is_unique and d.index.is_unique and set(d.index)==set(flags.index)
    flags=flags.loc[d.index]
    for a,b in [('bracket','bracket'),('earlier_espn','earlier_espn'),('same_reported','same_open'),('pre_all','before_all')]:
        assert np.array_equal(flags[a],d[b]),a
    assert (time(d['asof'])<time(d.observed)).all()
    tr=get('folds');assert (time(tr.last_label)<time(tr.cutoff)).all()
    tr=get('speed/folds');assert (time(tr.last_label)<time(tr.day)).all()
    assert digest(OUT/'remaining.csv')==digest(Path('research_v2/independent/remaining.csv'))
    a=get('red/primary').iloc[0]
    pred=get('speed/movement').query("panel=='primary' and model=='expected_move' and target=='actual'").iloc[0]
    stake=get('speed/execution').query("panel=='primary' and model=='expected_move' and cut==1 and delay==2 and points==0 and cents==0").iloc[0]
    assert np.allclose([a.mae_oof,a.mae_hold,a.paired,a.seen,a.roi],[pred.mae,pred.from_zero,pred.n,stake.visible,stake.roi])
    assert get('red/sixty').max_delta.max()<1e-8
    for i in get('red/stream').itertuples():
        r=get('market/stream').query('points==0 and cents==0 and delay==@i.delay').iloc[0]
        assert np.isclose(i.roi,r.roi)
    # All study rows have a persistent ID and a pointer back to their detailed metrics.
    families={'openers/families':'Architecture vs baseline','openers/ablations':'Drop or add block','openers/by_season':'Source and season','openers/calibration':'Movement reliability','openers/intervals':'Movement interval','openers/transfer_stats':'Historical model on observed quotes','openers/shift':'Time and price slices','basket/ablation':'Basketball controls','basket/closing_diagnostic':'Historical final score','speed/movement':'Opening move','speed/refresh':'Prior ratings refresh','speed/subsets':'Launch sensitivity','speed/speed':'Time to first change','speed/direction':'Direction probability','speed/direction_vs_up':'Sign vs up','speed/attrition':'Latency retention','speed/execution':'Observed price survival','speed/archive_paper':'Reported price simulation','speed/score_check':'Secondary score test','speed/collision_replication':'Repaired identities','speed/magnitude':'Magnitude bands','speed/first_bins':'Forecast bands','market/forecast':'Fair price MAE','market/leadership':'Market leader','market/price_first':'Price precedes total','market/disagreements':'Cross-book survival','market/execution':'Fixed window execution','market/stream':'First positive EV','market/stream_sensitivity':'Sensitivity','market/validation':'Market paired inference','tests':'Horizon validation','hypothetical':'No-delay synthetic policy','remaining':'V2 replication','red/primary':'Replication','red/sixty':'Replication','red/stream':'Replication'}
    rows=[]
    for src,name in families.items():
        for i,r in get(src).iterrows():
            cfg={k:r[k] for k in ['sample','panel','label','h','book','other','first','access','season','n','target','model','reference','baseline','block','family','test','delay','cut','points','cents','event','sd','rule','polls','subset','state','interval','bucket','visible','max_decision_age','ev_cutoff'] if k in r and pd.notna(r[k])}
            rows.append(dict(id=src.replace('/','-')+'-'+str(i+1).zfill(4),question=name,study=src+'.csv',record=i+1,configuration=json.dumps(cfg,default=str),gain=r.get('gain',r.get('contribution',np.nan)),roi=r.get('roi',np.nan),p=r.get('p',np.nan),holm_family=r.get('holm',r.get('holm_all',r.get('holm_p',np.nan))),status='reproduced' if src.startswith('red/') else 'development_only'))
    x=pd.DataFrame(rows)
    x['holm_all_published_p']=holm(x.p)
    x.to_csv(OUT/'registry.csv',index=False)
    # A quoted change is not evidence of a transaction.
    manifest={str(p):digest(p) for p in [*RAW.rglob('*.gz'),RAW/'quote_polls.txt',RAW/'quotes.csv',RAW/'totals.csv',Path('data/processed/games.parquet'),Path('research_v2/artifacts/model.json'),Path('frozen/v1/model.json'),*Path('research_v3').rglob('*.py'),*Path('research_v3').rglob('*.html')]}
    (OUT/'checkpoint.json').write_text(json.dumps(dict(version='V3.1-dev',v2_parent='942ebeb4afc332ba4c82cb1b7a5d4f3e2c60389d',archive='d5619c75c32e500da843ee3865ced4e1f8abc505',last_poll=health['end'],records=len(x),promotion=False,independent_replay='passed',sha256=manifest),indent=2))
    print('Rows indexed:',len(x))
if __name__=='__main__':main()
