"""Engineering parity only. Synthetic receipts and tips. No evaluation labels."""
from pathlib import Path
from hashlib import sha256
from time import perf_counter
import json

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from research_v2.estimator import apply_head
from research_v2.features import movement_design
from research_v3.openers import data
from research_v3.basket import early
from .build import ROOT, FILES, HISTORY, build
from .pricing import score_state, digest

OUT = ROOT/'work4/pregame'
DAY = pd.Timestamp('2026-02-07')
ASOF = '2026-02-06T14:00:00+00:00'
OBS = '2026-02-06T14:01:00+00:00'


def make_example(folder):
    folder.mkdir(parents=True,exist_ok=True)
    g = data.raw()
    hist = g[g.season.lt(2026)][HISTORY].copy()
    # Only the necessary prior basketball inputs enter the files. Game-day
    # ratings are distinct archived snapshots, effective one day earlier.
    idx = (g.season==2026)&(g.date<=DAY-pd.Timedelta(days=2))
    boxes = g[idx].copy()
    boxes['final_utc'] = (boxes.date+pd.Timedelta(days=1)).dt.strftime('%Y-%m-%dT03:00:00Z')
    boxes['received_utc'] = (boxes.date+pd.Timedelta(days=1)).dt.strftime('%Y-%m-%dT10:00:00Z')
    ratings = []
    for i in (1,2):
        key = f't{i}_tm_'
        z = g.loc[idx,['season',f'team{i}',key+'asof',*[key+k for k in early.FEATURES]]].copy()
        z.columns = ['season','team','rated',*early.FEATURES]
        z['received_utc'] = (z.rated+pd.Timedelta(days=1)).dt.strftime('%Y-%m-%dT11:00:00Z')
        ratings.append(z)
    ratings = pd.concat(ratings,ignore_index=True)
    schedule = g[g.date==DAY].copy()
    schedule['game_id'] = schedule.espn_id.fillna('archive:'+schedule.muid).astype(str)
    schedule['tip_utc'] = '2026-02-08T00:00:00+00:00'
    schedule['received_utc'] = '2026-02-06T12:00:00Z'
    manifest = dict(schema='basketball-v4.1',simulation=True,files={},complete_through='2026-02-05',
                    d1_finals_expected=len(boxes),sealed_utc='2026-02-06T13:45:00Z')
    for k,df in [('schedule',schedule),('boxes',boxes),('ratings',ratings),('history',hist)]:
        file = folder/(k+'.parquet')
        df[FILES[k]].to_parquet(file,index=False)
        manifest['files'][k]=dict(source='V3 archive, simulated clock',rows=len(df),
                sha256=sha256(file.read_bytes()).hexdigest(),received_utc='2026-02-06T13:40:00Z')
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return g,schedule


def first_observation_check():
    receipts = pd.read_csv(ROOT/'data/forward/box_scores.csv',usecols=['obs_ts_utc'])
    observations = pd.read_csv(ROOT/'work3/speed/predictions.csv',usecols=['observed'])
    start = pd.to_datetime(receipts.obs_ts_utc,utc=True).min()
    observed = pd.to_datetime(observations.observed,utc=True)
    assert (observed<start).all()
    pd.DataFrame([dict(panel='V3 first observed',rows=len(observed),last_first_observed=observed.max(),
        first_box_receipt=start,seconds_after=(start-observed.max()).total_seconds(),
        eligible_for_full_state=int((observed>start).sum()))]).to_csv(OUT/'availability.csv',index=False)


def reference(g,schedule,ready):
    # Hold opening values outside state construction. This parity check uses
    # the final coefficients on training examples, never as a performance test.
    op = pd.read_parquet(ROOT/'work3/openers/base.parquet',
        columns=['book','source','rowid','date','open_total'])
    op = op[(op.source=='explicit')&(op.book=='DraftKings')&(op.date==DAY)].set_index('rowid')
    sample=schedule.loc[schedule.game_id.isin(ready)&schedule.index.isin(op.index)]
    ids = sample.index
    x,ex = (pd.read_parquet(ROOT/'work3/openers'/name).iloc[ids].set_axis(ids)
            for name in ('x.parquet','extra.parquet'))
    model = json.loads((ROOT/'work3/openers/expanded.json').read_text())
    pre = json.loads((ROOT/'work3/basket/v3a.json').read_text())
    independent = early.predict(pre,early.design(early.snapshots(g,4).loc[ids])[pre['features']])
    vectors = pd.concat([x,ex],axis=1)
    rows = []
    for key,opens in [('archived',op.loc[ids].open_total),('lower',pd.Series(80.,index=ids)),
                      ('upper',pd.Series(250.,index=ids))]:
        z = movement_design(x.drop(columns='pre'),opens)
        z['simple_gap'] = x.pre-opens
        direct = apply_head(model,pd.concat([z,ex],axis=1))
        for i,(idx,game) in enumerate(sample.iterrows()):
            a = ready[game.game_id]
            actual = score_state(a,OBS,opens[idx],simulation=True)
            delta = (vectors.loc[idx]-pd.Series(a['basketball'])).abs()
            assert delta.notna().all()
            rows.append(dict(simulation=True,game_id=game.game_id,case=key,opening=opens[idx],
                original=direct[i],repriced=actual['expected_movement'],
                movement_abs_error=abs(direct[i]-actual['expected_movement']),
                close_abs_error=abs(direct[i]+opens[idx]-actual['estimated_close']),
                pre_abs_error=abs(independent[i]-a['pre_model']),
                feature_max_abs_error=delta.max(),largest_feature=delta.idxmax()))
    return pd.DataFrame(rows)


def main():
    g,s = make_example(OUT/'example')
    first_observation_check()
    t = {}
    results = build(OUT/'example', ASOF, simulation=True, timings=t)
    ready = {a['game_id']:a for a in results if a['status']=='ready'}
    print(pd.Series([a['reason'] or 'ready' for a in results]).value_counts(),flush=True)
    assert ready
    sample = list(ready.values())[0]
    (OUT/'example_state.json').write_text(json.dumps(sample,indent=2,allow_nan=False)+'\n')
    start=perf_counter()
    with (OUT/'example_states.jsonl').open('w') as f:
        for record in results:
            f.write(json.dumps(record,allow_nan=False)+'\n')
    t['serialize_slate_ms']=1000*(perf_counter()-start)
    parity = reference(g,s,ready)
    parity.to_csv(OUT/'equivalence.csv',index=False)
    print(parity.filter(regex='error').max(),flush=True)
    trials = []
    for _ in range(50):
        for a in ready.values():
            start=perf_counter()
            score_state(a,OBS,145.5,simulation=True)
            trials.append(1000*(perf_counter()-start))
    t.update(reprice_median_ms=np.median(trials),reprice_p95_ms=np.percentile(trials,95),
             reprice_p99_ms=np.percentile(trials,99))
    print(t)
    pd.DataFrame([dict(simulation=True,slate=len(results),ready=len(ready),reprice_calls=len(trials),**t)]).to_csv(
        OUT/'timing.csv',index=False)
    pd.DataFrame([dict(simulation=True,games=parity.game_id.nunique(),strike_checks=len(parity),
        **parity.filter(regex='error').max().to_dict())]).to_csv(OUT/'summary.csv',index=False)
    assert len(parity)>0 and parity.filter(regex='error').max().max()<1e-9


if __name__=='__main__':
    with threadpool_limits(limits=1):
        main()
