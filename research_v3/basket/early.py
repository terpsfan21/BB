"""Market-free archived ratings and independently maintained alternatives.
All forward rows are reconstructions. No production or prospective journal is read.
"""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

GRID = (.002, .01, .05, .2, 1.)
FEATURES = ('adjoe', 'adjde', 'adjt')


def snapshots(g, lag=4):
    """Last within-season archived dated rating with effective date <= D-lag.
    The historical panel records team snapshots only on team game dates.
    """
    if lag < 1:
        raise ValueError('positive day embargo required')
    parts = []
    for i in [1, 2]:
        a = g[['season', 'date', f'team{i}', f't{i}_tm_asof'] + [
            f't{i}_tm_{k}' for k in FEATURES]].copy()
        a.columns = ['season', 'date', 'team', 'rated'] + list(FEATURES)
        if not (a.rated == a.date - pd.Timedelta(days=1)).all():
            raise ValueError('unexpected rating time')
        parts.append(a)
    panel = pd.concat(parts)
    keys = ['season','team','rated']
    panel = panel.drop_duplicates(keys, keep=False).sort_values('rated').drop(columns='date')
    out = g[['season','date','neutral']].copy()
    for i in [1, 2]:
        target = g[['season',f'team{i}']].rename(columns={f'team{i}':'team'}).copy()
        target['idx'] = g.index
        target['cut'] = (g.date - pd.Timedelta(days=lag)).astype(panel.rated.dtype)
        t = pd.merge_asof(target.sort_values('cut'),panel,left_on='cut',right_on='rated',
                          by=['season','team'],direction='backward').set_index('idx')
        if (t.rated > t.cut).any():
            raise AssertionError('future rating')
        out[f'age{i}'] = (g.date-t.rated).dt.days
        for k in FEATURES:
            out[f'{k}{i}'] = t[k]
    return out


def design(a):
    """Symmetric features. No outcome, betting price or schedule-wide inputs."""
    t, u, o, p, d, e = (a[k].astype(float) for k in
        ['adjt1','adjt2','adjoe1','adjoe2','adjde1','adjde2'])
    elapsed = (a.date-pd.to_datetime((a.season-1).astype(str)+'-11-01')).dt.days.clip(0)
    return pd.DataFrame(dict(tempo=t+u, tempo_gap=(t-u).abs(), pace_inter=(t-69)*(u-69),
        offense=o+p, defense=d+e, strength_gap=(o-d-p+e).abs(), net=o+p-d-e,
        interaction=(o-105)*(e-105)+(p-105)*(d-105), pace_eff=(t+u-138)*(o+p+d+e-420),
        neutral=a.neutral.astype(float), early=np.exp(-elapsed/30), elapsed=elapsed))


def fit(x, y, a):
    x, y = x.to_numpy(dtype=float), y.to_numpy(dtype=float)
    mu, sd = x.mean(0), x.std(0)
    sd[sd < 1e-8] = 1
    z = ((x-mu)/sd).clip(-5, 5)
    b = np.linalg.solve(z.T@z + np.eye(x.shape[1])*a*len(y), z.T@(y-y.mean()))
    return dict(mean=mu.tolist(), sd=sd.tolist(), coef=b.tolist(), intercept=y.mean(),
                penalty=a, n=len(y))


def predict(m, x):
    z = ((x.to_numpy(dtype=float)-m['mean'])/m['sd']).clip(-5,5)
    return z@np.asarray(m['coef'])+m['intercept']


def walk(g, x, target, first=2018):
    """Nested, prequential outer season. Inner validation expands on earlier seasons."""
    ok = x.notna().all(axis=1) & target.notna() & (g.season>=2016)
    losses = np.zeros(len(GRID))
    pred = pd.Series(np.nan,index=x.index)
    choices = []
    for season in range(first, 2027):
        tr, te = ok & (g.season<season), ok & (g.season==season)
        if not tr.any() or not te.any():
            continue
        pick = int(losses.argmin()) if choices else 3
        choices.append(dict(season=season, nfit=int(tr.sum()), ntest=int(te.sum()), alpha=GRID[pick]))
        for j, a in enumerate(GRID):
            forecast = predict(fit(x[tr], target[tr], a), x[te])
            if pick == j:
                pred.loc[te] = forecast
            losses[j] += ((forecast-target[te])**2).sum()
    final = fit(x[ok],target[ok],GRID[losses.argmin()])
    final['features'] = x.columns.tolist()
    final['penalties'] = choices
    return pred, final


def archive(root):
    """Audit effective ratings against each source JSON. File stamp is a receipt proxy."""
    hist = pd.read_csv(root/'rating_history.csv')
    batches = []
    for file in sorted((root/'ratings_current').glob('202612*T*.json.gz')):
        ts = pd.to_datetime(file.name[:14],format='%Y%m%dT%H%MZ',utc=True)
        if ts >= pd.Timestamp('2026-12-24T00:00Z'):
            continue
        snapshot = str((ts-pd.Timedelta(days=1)).date())
        src = hist[hist.snapshot.eq(snapshot)].set_index('team')
        with gzip.open(file,'rb') as gz:
            rows = json.load(gz)
            stamp = pd.Timestamp(gz.mtime, unit='s', tz='UTC')
        if not ts <= stamp < ts+pd.Timedelta(minutes=5):
            raise ValueError(f'archive write time inconsistent on {snapshot}')
        tab = pd.DataFrame([[r[1],r[4],r[6],r[44]] for r in rows],
                           columns=['team',*FEATURES]).set_index('team')
        if len(src)!=len(tab) or not np.allclose(src.loc[tab.index,list(FEATURES)],
                                                tab[list(FEATURES)],rtol=1e-7):
            raise ValueError(f'rating archive disagreement on {snapshot}')
        batches.append((ts+pd.Timedelta(minutes=5),snapshot,tab))
    if len(batches) != hist[hist.snapshot<'2026-12-23'].snapshot.nunique():
        raise ValueError('Incomplete rating snapshots. Supply pinned BB data/forward via --forward')
    return batches


def forward(root, model):
    """Start after both the observed matchup and the ratings file. No future schedule updates."""
    p = pd.read_csv(root/'predictions.csv', dtype={'espn_id':str})
    p = p[(p.kind=='prospective') & (p.model=='frozen_v1') & p.espn_id.notna()
          & p.game_date.between('2026-12-09','2026-12-23')].copy()
    p['seen'] = pd.to_datetime(p.run_ts_utc,utc=True)
    p['tip'] = pd.to_datetime(p.tip_utc,utc=True)
    p = p[p.seen < p.tip].sort_values('seen').drop_duplicates('espn_id')
    batches = archive(root)
    records = []
    for e in p.itertuples():
        prior = []
        schedule = e.seen + pd.Timedelta(minutes=1)
        for ready, effective, tab in batches:
            asof = max(ready, schedule)
            if asof >= e.tip or effective >= e.game_date:
                continue
            if e.team1_away not in tab.index or e.team2_home not in tab.index:
                continue
            row = dict(espn_id=e.espn_id, asof=asof, ratings_date=effective, schedule_seen=e.seen,
                       tip=e.tip, neutral=e.neutral, season=e.season, date=pd.Timestamp(e.game_date))
            for i, team in enumerate([e.team1_away,e.team2_home], start=1):
                for k in FEATURES:
                    row[k+str(i)] = tab.loc[team,k]
            prior.append(row)
        records.extend(prior)
    frame = pd.DataFrame(records).drop_duplicates(['espn_id','asof'],keep='last')
    frame['v3a'] = predict(model,design(frame)[model['features']])
    frame['sigma'] = model['sigma_early']
    result = frame[['espn_id','asof','v3a','sigma','ratings_date','schedule_seen','tip']].copy()
    result['lead_h'] = (result.tip-result['asof']).dt.total_seconds()/3600
    for k in ['asof','schedule_seen','tip']:
        result[k] = result[k].dt.strftime('%Y-%m-%dT%H:%M:%SZ')
    return result.sort_values(['asof','espn_id'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--forward', type=Path, default=Path('data/forward'))
    parser.add_argument('--out', type=Path, default=Path('work3/basket'))
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True,exist_ok=True)
    g = pd.read_parquet('data/processed/games.parquet')
    g = g[g.season.between(2016,2026)].reset_index(drop=True)
    panel = snapshots(g)
    x = design(panel)
    forecast, model = walk(g,x,g.total)
    early = g.date.dt.month.isin([11,12]) & (g.season>=2019)
    model['sigma_early'] = float(np.sqrt(((g.total[early]-forecast[early])**2).mean()))
    model['label'] = 'V3A-early-v1'
    model['last_training_season'] = 2026
    (out/'v3a.json').write_text(json.dumps(model,indent=2)+'\n')
    updates = forward(args.forward, model)
    updates.to_csv(out/'forecast_updates.csv',index=False)
    first = updates.drop_duplicates('espn_id')
    first.to_csv(out/'forecasts.csv',index=False)
    print('Available forecasts',len(first),'updates',len(updates), 'sigma', model['sigma_early'])
    print(first.lead_h.describe())
    from .studies import run
    run(g,x,forecast,panel,out)


if __name__ == '__main__':
    main()
