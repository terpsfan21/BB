"""Paired ablations and later-season test of the second-half component."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from research_v2.features import design as v2_design
from .early import fit,predict,walk
from .internal import BLOCKS,HALF,cutoff,daily_state

KEY = ['season','muid']


def holm(p):
    p = np.asarray(p)
    index = p.argsort()
    adjusted = np.ones(len(p))
    adjusted[index] = np.minimum(1,np.maximum.accumulate(p[index]*np.arange(len(p),0,-1)))
    return adjusted


def compare(g,base,full,sub):
    gain = ((base-g.total)**2-(full-g.total)**2).where(sub).dropna()
    mean = gain.mean()
    dates = g.loc[gain.index,'date']
    d = gain.groupby(dates).agg(['sum','size'])
    se=np.sqrt(((d['sum']-mean*d['size'])**2).sum()*len(d)/(len(d)-1))/len(gain)
    probability=2*stats.t.sf(abs(mean)/se,len(d)-1) if se else 1.
    ci=stats.t.ppf(.975,len(d)-1)*se
    rng=np.random.default_rng(37249)
    st=[]
    for _,v in gain.groupby(g.loc[gain.index,'season']):
        weeks=v.groupby(dates.loc[v.index].dt.to_period('W')).agg(['sum','size']).to_numpy()
        st.append(weeks[rng.integers(0,len(weeks),size=(2000,len(weeks)))].sum(axis=1))
    st=np.stack(st).sum(axis=0)
    low,high=np.quantile(st[:,0]/st[:,1],[.025,.975])
    return dict(n=len(gain),days=len(d),baseline_rmse=np.sqrt(((base-g.total)**2).loc[gain.index].mean()),
                model_rmse=np.sqrt(((full-g.total)**2).loc[gain.index].mean()),
                delta_mse=mean,day_lo=mean-ci,day_hi=mean+ci,week_lo=low,week_hi=high,p=probability)


def description(g,entries,sub):
    answer=[]
    ind=g.index[sub & entries.notna().all(axis=1)]
    for c in entries.columns:
        err=entries.loc[ind,c]-g.total.loc[ind]
        for s,series in [('pooled',err),*err.groupby(g.season.loc[ind])]:
            answer.append(dict(season=s,model=c,n=len(series),bias=series.mean(),
                          mae=series.abs().mean(),rmse=np.sqrt((series**2).mean())))
    return answer


def fixed(g,x,idx,y,years):
    """Reproduce legacy fixed penalty using sample rather than population z-scores."""
    out=pd.Series(np.nan,index=g.index)
    for yr in years:
        tr,te=(g.season<yr)&idx,(g.season==yr)&idx
        z=((x-x[tr].mean())/x[tr].std().replace(0,1)).clip(-5,5)
        zt=z[tr].to_numpy(float)
        yt=y[tr].to_numpy(float)
        m,b=zt.mean(0),yt.mean()
        zt=zt-m
        coef=np.linalg.solve(zt.T@zt + .2*len(yt)*np.eye(zt.shape[1]),zt.T@(yt-b))
        out.loc[te]=(z[te].to_numpy(float)-m)@coef+b+g.close_total[te]
    return out


def late(g,h2):
    """Match V2 on its development cohort, decompose the signal and test a hold-forward proxy."""
    prior=pd.read_parquet('data/processed/pbp_features_discovery.parquet')
    both=pd.concat([g[['date','team1']].rename(columns={'team1':'team'}),
                    g[['date','team2']].rename(columns={'team2':'team'})])
    no_dups=~g.date.isin(both.loc[both.duplicated(keep=False),'date'])
    pbp=g[KEY].merge(prior[KEY+['h2_share','late2']],how='left',on=KEY,validate='1:1')
    x,_=v2_design(g)
    y=g.total-g.close_total
    valid=g.season.between(2018,2022)&pbp[['late2','h2_share']].notna().all(axis=1)&no_dups&y.notna()
    years=range(2020,2023)
    base=fixed(g,x,valid,y,years)
    for cols in [['late2','h2_share'],['late2'],['h2_share']]:
        p=fixed(g,pd.concat([x,pbp[cols]],axis=1),valid,y,years)
        yield 'pbp_2018_22','+'.join(cols),base,p
    ok=(g.season>=2018)&h2.notna().all(axis=1)&no_dups&y.notna()
    for tag, years in [('2018_22',range(2020,2023)),('2023_26',range(2023,2027))]:
        base=fixed(g,x,ok,y,years)
        full=fixed(g,pd.concat([x,h2],axis=1),ok,y,years)
        yield 'proxy_'+tag,'second_half_only',base,full


def run(g,x,forecast,panel,out):
    h=pd.read_parquet('data/processed/p2_games.parquet')
    g=g.merge(h[KEY+['h1_total','h2_total','open_total']],how='left',on=KEY,validate='1:1')
    states=daily_state(g)
    f4,f1=[cutoff(g,states,lag) for lag in (4,1)]
    z=f4.drop(columns=HALF)
    variants={}
    for k,features in [('internal4',z),('internal1',f1.drop(columns=HALF)),('hybrid4',
            pd.concat([x,z.drop(columns='neutral').add_prefix('box_')],axis=1))]:
        variants[k],model=walk(g,features,g.total)
        (out/(k+'.json')).write_text(json.dumps(model,indent=2)+'\n')
    sub=g.season.between(2019,2026)
    point=pd.DataFrame({'early4':forecast,**variants,'market_close':g.close_total})
    description_rows=description(g,point,sub)
    pd.DataFrame(description_rows).to_csv(out/'historical.csv',index=False)
    with_open=point.assign(market_archived_open=g.open_total)
    pd.DataFrame(description(g,with_open,sub)).to_csv(out/'historical_open.csv',index=False)
    pd.DataFrame(dict(season=g.season,available=forecast.notna(),
        min_age=np.minimum(panel.age1,panel.age2),max_age=np.maximum(panel.age1,panel.age2))
        ).groupby('season').agg(n=('season','size'),eligible=('available','sum'),
        median_staler_days=('max_age','median'),youngest=('min_age','min')).to_csv(out/'historical_inputs.csv')
    tests=[]
    years=[]
    def add(family,test,base,full,where=sub):
        tests.append(dict(family=family,test=test,**compare(g,base,full,where)))
        gain=((base-g.total)**2-(full-g.total)**2).where(where).dropna()
        for yr,vals in gain.groupby(g.season.loc[gain.index]):
            years.append(dict(family=family,test=test,season=yr,n=len(vals),delta_mse=vals.mean()))
    add('point','market_close_to_early4',g.close_total,forecast)
    add('point','market_open_to_early4',g.open_total,forecast)
    add('point','internal4_to_early4',point.internal4,forecast)
    add('point','internal4_to_internal1',point.internal4,point.internal1)
    add('point','early4_to_hybrid4',forecast,point.hybrid4)
    for k,cols in BLOCKS.items():
        reduced,_=walk(g,z.drop(columns=cols),g.total)
        add('internal4_block',k,reduced,point.internal4)
    for family,label,base,full in late(g,f1[HALF]):
        add(family,label,base,full)
    table=pd.DataFrame(tests)
    table['holm_all']=holm(table.p)
    table.to_csv(out/'ablation.csv',index=False)
    pd.DataFrame(years).to_csv(out/'ablation_season.csv',index=False)
    print(table[['family','test','n','delta_mse','week_lo','week_hi','holm_all']].round(4).to_string(index=False))
    # A model for archival close errors using only older independent OOF forecasts.
    # Current closing line is a diagnostic feature and must never enter a pre-close model.
    anchored=pd.DataFrame({'line':g.close_total,'gap':forecast-g.close_total})
    anchored['internal_update']=point.internal1-point.internal4
    anchored['hybrid_gap']=point.hybrid4-forecast
    side={}
    for label,cols in [('line_only',['line']),('line_early',['line','gap']),
                       ('line_all',list(anchored))]:
        adjust,_=walk(g,anchored[cols].where(anchored.notna().all(axis=1),np.nan),
                      g.total-g.close_total,first=2019)
        side[label]=adjust+g.close_total
    report=[]
    for tag,base,full in [('market_to_line',g.close_total,side['line_only']),
                          ('line_to_early',side['line_only'],side['line_early']),
                          ('early_to_all',side['line_early'],side['line_all']),
                          ('market_to_all',g.close_total,side['line_all'])]:
        report.append(dict(test=tag,**compare(g,base,full,(g.season>=2020))))
    out2=pd.DataFrame(report)
    out2['holm_family']=holm(out2.p)
    out2.to_csv(out/'closing_diagnostic.csv',index=False)
    print(out2.round(4).to_string(index=False))
