"""Count archived game dates and replayed observation times separately."""
import numpy as np
import pandas as pd
from .paths import load, OUT, CUTS, DK, ratio


def pair_correlation(sig, by, col):
    """Pearson r across both orders of every distinct pair in each cluster."""
    q = sig[[by,col]].dropna().copy()
    q['square'] = q[col] ** 2
    g = q.groupby(by).agg(n=(col,'size'), s=(col,'sum'), ss=('square','sum'))
    pairs = int((g.n*(g.n-1)).sum())
    if not pairs:
        return 0, np.nan
    mean = ((g.n-1)*g.s).sum()/pairs
    var = ((g.n-1)*g.ss).sum()/pairs - mean**2
    cov = (g.s**2-g.ss).sum()/pairs - mean**2
    return pairs//2, cov/var if var > 1e-10 and pairs >= 6 else np.nan


def summarize(daily):
    y = daily.signals
    return dict(days=len(daily), days_with_games=(daily.games>0).sum(),
                games=daily.games.sum(), signals=y.sum(), overs=daily.overs.sum(),
                unders=daily.unders.sum(), mean=y.mean(), median=y.median(),
                max=y.max(), zero=(y==0).sum(), zero_rate=(y==0).mean(),
                zero_with_games=((y==0)&(daily.games>0)).sum(),
                mean_on_covered_days=y[daily.games>0].mean(),
                peak_share=ratio(y.max(),y.sum()))


def strata(index):
    yield 'all', 'all', np.ones(len(index),dtype=bool)
    yield 'weekday', 'Mon-Fri', index.dayofweek<5
    yield 'weekday', 'Sat-Sun', index.dayofweek>=5
    yield 'period', 'Nov-Dec', index.month>=11
    yield 'period', 'Jan-Apr', index.month<=4


def tabulate(g, ix):
    return g.groupby('day')[['games','signals','overs','unders']].sum().reindex(ix,fill_value=0)


def conf_stats(g,ix,key):
    frames = []
    for col in ['t1_conf','t2_conf']:
        frames.append(g[['day','espn_id','games','signals','overs','unders']].assign(conf=g[col]))
    any_team = pd.concat(frames).drop_duplicates(['espn_id','conf'])
    for conf,a in any_team.groupby('conf'):
        yield dict(**key,axis='involving',group=conf,**summarize(tabulate(a,ix)))
    for same,a in g.groupby(g.t1_conf == g.t2_conf):
        yield dict(**key,axis='matchup',group='same_conf' if same else 'different_conf',
                   **summarize(tabulate(a,ix)))


def overlap(q):
    out = []
    for season,d in q.groupby('season'):
        for model in ('G','K'):
            wide = d.pivot(index=['day','espn_id'],columns='book',values=model)
            for t in CUTS:
                hits = (wide.abs()>=t) & wide.ne(0)
                common = wide.dropna() if len(wide.columns)==2 else wide.iloc[:0]
                two = wide[hits.sum(axis=1)==2]
                out.append(dict(season=season,model=model,threshold=t,quotes=int(hits.values.sum()),
                    games=len(wide),signaled_games=hits.any(axis=1).sum(),shared_games=len(common),
                    both_qualified=len(two),opposite_sides=(two.prod(axis=1)<0).sum(),
                    shared_forecast_r=common.iloc[:,0].corr(common.iloc[:,1]) if len(common)>1 else np.nan))
    return pd.DataFrame(out)


def run():
    OUT.mkdir(exist_ok=True,parents=True)
    q = pd.read_parquet('work4/candidates.parquet').query("source=='explicit'").copy()
    assert q.season.max() == 2026 and q[['G','K']].notna().all().all()
    assert not q.duplicated(['season','book','espn_id']).any()
    assert q.groupby(['season','espn_id']).date.nunique().max() == 1
    keys = ['season','muid','espn_id']
    conf = pd.read_parquet('data/processed/p2_games.parquet',columns=keys+['t1_conf','t2_conf'])
    q = q.merge(conf,on=keys,how='left',validate='m:1')
    assert q[['t1_conf','t2_conf']].notna().all().all()
    q['day'] = q.date
    q['actual'] = q.move_actual
    overlap(q).to_csv(OUT/'overlap.csv',index=False)
    obs = load()
    obs['day'] = obs.utc
    obs['retained2'] = np.where(obs.side>0,obs.ov2,obs.un2)
    sets = [(year,book,g,model,'archive_game_date') for (year,book),g in q.groupby(['season','book'])
            for model in ('G','K')]
    sets.append((2027,DK,obs,'expected_move','first_observed_utc'))
    volume, daily, leagues, clusters = [], [], [], []
    for year,book,g,model,clock in sets:
        historical = clock == 'archive_game_date'
        ix = pd.date_range(g.day.min(),g.day.max(),name='day')
        for cut in CUTS:
            key = dict(clock=clock,season=year,book=book,model=model,threshold=cut)
            flag = (g[model].abs()>=cut) & g[model].ne(0)
            a = g.assign(games=1,signals=flag.astype(int),overs=(flag & (g[model]>0)).astype(int),
                         unders=(flag & (g[model]<0)).astype(int))
            day = tabulate(a,ix)
            if historical:
                leagues.extend(conf_stats(a,ix,key))
            else:
                day['exact2'] = a[flag & a.retained2].groupby('day').size().reindex(ix,fill_value=0)
            daily.append(day.reset_index().assign(**key))
            for axis,label,mask in strata(ix):
                if mask.any():
                    volume.append(dict(**key,axis=axis,group=label,**summarize(day[mask])))
            sig = a[flag].copy()
            sig['side'] = np.sign(sig[model])
            sig['error'] = sig.actual - sig[model]
            sig['signed'] = sig.side * sig.actual
            for by in ['day'] if historical else ['day','observed']:
                size = sig.groupby(by).size()
                row = dict(**key,batch=by,signal_games=len(sig),batches=len(size),
                           multi_batches=(size>1).sum(),clustered_games=size[size>1].sum(),
                           peak_games=size.max() if len(size) else 0)
                for name in ['side','error','signed']:
                    row[name+'_pairs'], row[name+'_r'] = pair_correlation(sig,by,name)
                clusters.append(row)
    for name, rows in [('volume',volume),('conferences',leagues),('clusters',clusters)]:
        pd.DataFrame(rows).to_csv(OUT/(name+'.csv'),index=False)
    pd.concat(daily).to_csv(OUT/'daily.csv',index=False)


if __name__ == '__main__':
    run()
