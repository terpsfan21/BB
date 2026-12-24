"""Negative controls, timing, trigger robustness and independent transfer diagnostics."""
import numpy as np,pandas as pd,json
from .impact import S,OUT,F,metrics,save,grade,intervals,probs,payout
from research_v2.estimator import apply_head
from research_v3.basket.early import design
from .store import time
def refresh(d):
    model=json.loads((OUT/'openers/rating_only.json').read_text())
    pred=pd.read_csv(F/'predictions.csv')
    pred=pred[(pred.kind=='prospective')&(pred.model=='frozen_v1')].sort_values('run_ts_utc').drop_duplicates('espn_id')
    pred=pred[['espn_id','season','game_date','team1_away','team2_home','neutral','run_ts_utc']]
    a=pd.read_csv(OUT/'basket/forecast_updates.csv')[['espn_id','ratings_date','asof','v3a']]
    a['asof']=time(a['asof'])
    for lag in [0,6,24,48]:
        tmp=d[['espn_id','observed','opening','actual','date']].copy()
        tmp['cut']=time(tmp.observed)-pd.Timedelta(hours=lag)
        r=pd.merge_asof(tmp.sort_values('cut'),a.sort_values('asof'),left_on='cut',right_on='asof',by='espn_id',allow_exact_matches=False).dropna(subset=['v3a'])
        r=r.merge(pred,on='espn_id',validate='1:1')
        for i,n in [(1,'team1_away'),(2,'team2_home')]:
            tab=pd.read_csv(F/'rating_history.csv')[['snapshot','team','adjoe','adjde','adjt']]
            tab.columns=['ratings_date',n]+[z+str(i) for z in ['adjoe','adjde','adjt']]
            r=r.merge(tab,on=[n,'ratings_date'],validate='m:1')
        assert (r['asof']<r.cut).all() and (time(r.run_ts_utc)<r['asof']).all()
        x=design(r.assign(date=pd.to_datetime(r.game_date))).assign(opener=r.opening)
        d['refresh_'+str(lag)]=d.espn_id.map(pd.Series(apply_head(model,x),index=r.espn_id))
    return d
def run():
    d=pd.read_csv(S/'predictions.csv')
    d=d.merge(pd.read_csv(OUT/'openers/transfer.csv')[['espn_id','rating_only']],on='espn_id',validate='1:1')
    d=refresh(d)
    d['market_alone']=0.
    out=[]
    for label,g in [('all',d),('primary',d[d.bracket&d.expected_move.notna()])]:
        g=g.dropna(subset=['refresh_48','actual'])
        for k in ['rating_only','refresh_48','refresh_24','refresh_6','refresh_0']:
            out.append(metrics(g,k,label))
    save(out,'refresh')
    a=d[d.bracket&d.expected_move.notna()].copy()
    g=a.dropna(subset=['actual'])
    rows=[]
    for label,q in [('all',g),('observed_new',g[~g.earlier_espn & g.prior_peer & g.recent_delivery]),('up',g[g.expected_move>0]),('down',g[g.expected_move<0]),('first_change',g[g.first_delta.notna()])]:
        h=q[q.actual!=0]
        delta=(h.expected_move*h.actual>0)*1.-(h.actual>0)*1.
        rows.append(dict(sample=label,n=len(q),moved=len(h),up_preds=(q.expected_move>0).sum(),correct=(h.expected_move*h.actual>0).sum(),base_up=(h.actual>0).sum(),flat=len(q)-len(h),direction_adv=delta.mean(),**intervals(h,delta)))
    save(rows,'direction_vs_up')
    rows=[]
    for h in [2,5,10,15,30,60]:
        retained=np.where(a.expected_move>0,a['ov'+str(h)],a['un'+str(h)])
        for seen,q in [('yes',a[retained]),('no',a[~retained])]:
            rows.append(dict(delay=h,visible=seen,n=len(q),closed=q.actual.count(),signed=(q.actual*np.sign(q.expected_move)).mean(),mean_seconds=q['seconds'+str(h)].mean(),first_move_hits=(q.expected_move*q.first_delta).dropna().gt(0).mean(),first_move_n=q.first_delta.count()))
    save(rows,'attrition')
    # Sensitivity on all selected offers with a known close vs missingness. Do not restrict by score.
    rows=[]
    for subset,r in [('all',a),('not_seen_espn_before',a[~a.earlier_espn]),('any_peer',a[a.peer_count>0]),('first_or_alone',a[~a.prior_peer]),('delivery_under_60s',a[a.age<=60]),('before_all',a[a.before_all]),('older_than_48h',a[time(a.observed)-time(a['asof'])>=pd.Timedelta('48h')])]:
        rows.append(metrics(r,'expected_move',subset))
    save(rows,'subsets')
    arch=pd.read_parquet(OUT/'openers/families.parquet')
    rows=[]
    for (book,y),r in arch[arch.source.eq('explicit')].groupby(['book','season']):
        for m in ['core','expanded']:
            err=r.total-r.open_total
            # Economic control, not a separate fitted score forecast.
            ov,un=probs(r.open_total+r[m],r.open_total)
            idx=err!=0
            rows.append(dict(book=book,season=y,model=m,n=len(r),base_score_mae=err.abs().mean(),mae=(err-r[m]).abs().mean(),rmse=np.sqrt(((err-r[m])**2).mean()),brier=((ov/(ov+un)-(err>0))**2)[idx].mean()))
    save(rows,'score_check')
    # Same-book comparison without inherited ESPN IDs on the extra fixtures.
    key=['season','muid']
    check=arch[arch.source.eq('independent_schedule')].merge(pd.read_parquet(OUT/'identity/events.parquet')[key+['verified_identity']],on=key,validate='m:1') if 'verified_identity' in pd.read_parquet(OUT/'identity/events.parquet').columns else arch[arch.source.eq('independent_schedule')]
    collision=pd.read_csv(OUT/'identity/collision_audit.csv')
    if set(key)<=set(collision.columns):
        check=check.merge(collision[key].drop_duplicates().assign(recovered=True),on=key,how='left')
        rows=[]
        for (book,season,hit),v in check.groupby(['book','season',check.recovered.eq(True)]):
            if len(v)<3:continue
            r=v.assign(date=v.date.dt.strftime('%Y-%m-%d'),actual=v.move_actual)
            rows.append(metrics(r,'expanded',book+' '+str(season)+' recovered='+str(hit)))
        save(rows,'collision_replication')
if __name__=='__main__':run()
