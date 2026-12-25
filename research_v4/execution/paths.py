"""Descriptive V4 replay. No estimated fills, orders, interpolation, or post-cutoff data."""
from pathlib import Path
import numpy as np
import pandas as pd
from research_v3.panel import payout, probs, fair

OUT = Path('work4/execution')
DELAYS = (2, 5, 10, 15, 30, 60)
CUTS = (0, .5, 1, 1.5, 2, 3)
DK = 'DraftKings'


def load():
    d = pd.read_csv('work3/speed/predictions.csv')
    d = d[d.bracket & d.expected_move.notna()].copy()
    for col in ['observed', 'closed', 'tip', 'prev', 'asof']:
        d[col] = pd.to_datetime(d[col], utc=True, format='mixed')
    assert len(d) == 240 and d.actual.count() == 189 and d.pl_event.is_unique
    assert (d['asof'] < d.observed).all() and d.expected_move.ne(0).all()
    assert d.tip.max() < pd.Timestamp('2026-12-24', tz='UTC')
    assert (d.closed.isna() | ((d.closed > d.observed) & (d.closed < d.tip))).all()
    d['side'] = np.sign(d.expected_move)
    d['mag'] = d.expected_move.abs()
    d['signed'] = d.actual * d.side
    d['result'] = np.select([d.signed > 0, d.signed < 0, d.signed == 0],
                            ['correct', 'incorrect', 'flat'], default='unpaired')
    d['utc'] = d.observed.dt.tz_localize(None).dt.normalize()
    return d


def path(x, side, minutes=DELAYS):
    """x sorted, begins at an eligible quote. An interrupted path never restarts."""
    sec = (x.obs_ts_utc - x.obs_ts_utc.iloc[0]).dt.total_seconds().to_numpy()
    good = (x.valid & x.commence_utc.eq(x.commence_utc.iloc[0])).to_numpy()
    ok = good & (np.diff(sec, prepend=0) <= 135)
    n = np.logical_and.accumulate(ok).sum()
    assert n and np.all(np.diff(sec[:n]) > 0)
    sec = sec[:n]
    k, over, under = x[['point','price1','price2']].to_numpy()[:n].T
    price = over if side > 0 else under
    dx = k - k[0]
    juice = (over != over[0]) | (under != under[0])
    own = price != price[0]
    def first(event):
        return np.argmax(event) if event.any() else n
    strike, j, a = first(dx != 0), first(juice), first(own)
    sign = np.sign(dx[strike]) if strike < n else np.nan
    cat = ('unchanged_to_stop' if min(strike,j) == n else 'juice_first' if j < strike
           else 'strike_first' if strike < j else 'same_poll')
    def elapsed(i):
        return sec[i] / 60 if i < n else np.nan
    summary = dict(first=cat, juice_min=elapsed(j), strike_min=elapsed(strike),
                   own_loss_min=elapsed(min(strike,a)), stop_min=sec[-1]/60,
                   strike_seen=strike < n, own_price_first=a < strike,
                   other_only_first=(j < strike and j < a), first_side=side * sign,
                   first_delta=dx[strike] if strike < n else np.nan,
                   returned=bool((dx[strike:] == 0).any()),
                   crossed=bool((dx[strike:] * sign < 0).any()),
                   retraced=bool(strike < n and (np.diff(k[strike:]) * sign < 0).any()))
    records = []
    for h in minutes:
        i = np.searchsorted(sec, h*60)
        seen = i < n
        records.append(dict(minutes=h, seen=seen, elapsed=elapsed(i),
            exact=seen and min(strike,a) > i,
            both=seen and min(strike,j) > i, strike_kept=seen and strike > i,
            endpoint=seen and dx[i] == 0 and not own[i],
            any_price_first=j < strike and j <= i and j < n,
            strike_seen=strike <= i and strike < n,
            loss_seen=min(strike,a) <= i and min(strike,a) < n,
            k=k[i] if seen else np.nan, odds=price[i] if seen else np.nan,
            delta=dx[i] if seen else np.nan, opening_odds=price[0]))
    return summary, records


def replay(d):
    cols = ['obs_ts_utc','pl_event','book','valid','commence_utc','point','price1','price2']
    t = pd.read_parquet('work3/totals.parquet', columns=cols).sort_values('obs_ts_utc')
    assert t.obs_ts_utc.max() < pd.Timestamp('2026-12-22', tz='UTC')
    lookup = d.set_index('pl_event')
    summaries, rows = [], []
    for (pid, book), x in t[t.pl_event.isin(d.pl_event)].groupby(['pl_event','book']):
        r = lookup.loc[pid]
        # A peer quote must be present at the SAME observed instant and have the same tip.
        q = x[x.obs_ts_utc >= r.observed]
        if q.empty or q.obs_ts_utc.iloc[0] != r.observed or not q.valid.iloc[0] or q.commence_utc.iloc[0] != r.tip:
            continue
        if book == DK:
            assert x.obs_ts_utc.iloc[0] == r.observed and q.point.iloc[0] == r.opening
            assert q.price1.iloc[0] == r.price1 and q.price2.iloc[0] == r.price2
        key = dict(pl_event=pid, venue=book)
        info, records = path(q, r.side)
        summaries.append({**key, **info})
        rows.extend({**key, **v} for v in records)
    s = pd.DataFrame(summaries).merge(d.drop(columns='first_delta'), on='pl_event', validate='m:1')
    z = pd.DataFrame(rows).merge(d, on='pl_event', validate='m:1')
    assert (s.venue == DK).sum() == len(d)
    assert (s.venue != DK).sum() == d.peer_count.sum()
    for h, g in z[z.venue == DK].groupby('minutes'):
        np.testing.assert_allclose(g.elapsed * 60, g['seconds'+str(h)])
        np.testing.assert_array_equal(g.exact, np.where(g.side > 0, g['ov'+str(h)], g['un'+str(h)]))
    return s, z


def price_value(mu, line, odds, side, sd=17):
    over, under = probs(mu, line, sd)
    win = payout(odds)
    return np.where(side > 0, over*win-under, under*win-over)


def economics(z):
    z = z.copy()
    z['remaining'] = z.signed - z.side * z.delta
    z['point_loss'] = z.side * z.delta
    for sd in (15, 17, 19):
        mu = fair(z.closing, z.o2, z.u2, sd)
        tag = str(sd)
        z['base'+tag] = price_value(mu,z.opening,z.opening_odds,z.side,sd)
        z['now'+tag] = price_value(mu,z.k,z.odds,z.side,sd)
        z['loss'+tag] = z['base'+tag] - z['now'+tag]
    z['price_only'] = price_value(z.fair_close,z.k,z.opening_odds,z.side) - z.now17
    return z


def cuts(z):
    for cut in CUTS:
        yield 'threshold', str(cut), z[z.mag >= cut]
    for a,b in [(0,.25),(.25,.5),(.5,1),(1,np.inf)]:
        yield 'magnitude', f'[{a},{b})', z[(z.mag >= a) & (z.mag < b)]
    for label, g in z.groupby('result'):
        yield 'direction', label, g


def ratio(n,d):
    return n/d if d else np.nan


def retention(g):
    v = g[g.seen]
    n = len(g)
    return dict(n=n, observed=len(v), observed_rate=ratio(len(v),n),
        elapsed_p50=v.elapsed.median(), elapsed_p90=v.elapsed.quantile(.9),
        exact=g.exact.sum(), retention=ratio(g.exact.sum(),n), conditional=v.exact.mean(),
        strike_exact=g.strike_kept.sum(), strike_conditional=v.strike_kept.mean(),
        both_exact=g.both.sum(), endpoint_exact=g.endpoint.sum(),
        confirmed_loss=g.loss_seen.sum(), unresolved=(~g.seen & ~g.loss_seen).sum(),
        strike_changes=g.strike_seen.sum(), juice_first=g.any_price_first.sum(),
        conditional_strike_change=v.strike_seen.mean(),
        mean_lost_pts_visible=(v.side*v.delta).mean())


def values(g):
    # Separately report observed re-quotes and strict original-terms policy.
    # Never assign a missing close. Sums divided by all signals are documented contributions only.
    paired = g[g.actual.notna()]
    v = paired[paired.seen]
    e = paired[paired.exact]
    assert (v.closed > v.observed + pd.to_timedelta(v.elapsed,unit='min')).all()
    out = dict(paired=len(paired), visible_paired=len(v), retained_paired=len(e),
        opening_pts=paired.signed.mean(), opening_ev=paired.base17.mean(),
        matched_open_pts=v.signed.mean(), matched_open_ev=v.base17.mean(),
        requote_pts=v.remaining.mean(), requote_ev=v.now17.mean(),
        lost_pts=v.point_loss.mean(), lost_ev=v.loss17.mean(),
        lost_ev15=v.loss15.mean(), lost_ev19=v.loss19.mean(),
        lost_ev_price_component=v.price_only.mean(),
        exact_conditional_pts=e.signed.mean(), exact_conditional_ev=e.base17.mean())
    for suffix,den in [('all',len(g)),('paired',len(paired))]:
        for scale,start,now in [('pts','signed','remaining'),('ev','base17','now17')]:
            base = paired[start].sum()
            out[f'opening_{scale}_per_{suffix}'] = ratio(base,den) if len(paired) else np.nan
            for action, amount in [('exact',e[start].sum()), ('requote',v[now].sum())]:
                out[f'{action}_{scale}_per_{suffix}'] = ratio(amount,den) if len(paired) else np.nan
                out[f'{action}_lost_{scale}_per_{suffix}'] = ratio(base-amount,den) if len(paired) else np.nan
    return out


def describe(s):
    rows = []
    for book, b in s.groupby('venue'):
        for axis, name, g in cuts(b):
            if book != DK and (axis != 'threshold' or name != '0'):
                continue
            v = g[g.strike_seen]
            p = v[v.actual.notna()] if book == DK else v.iloc[:0]
            u = g[g['first'] == 'juice_first']
            rows.append(dict(book=book,axis=axis,group=name,n=len(g),
                juice_first=len(u), juice_then_strike=u.strike_seen.sum(),
                own_price_first=g.own_price_first.sum(), other_only_first=g.other_only_first.sum(),
                strike_first=(g['first']=='strike_first').sum(), both_first=(g['first']=='same_poll').sum(),
                unchanged_to_stop=(g['first']=='unchanged_to_stop').sum(), first_strikes=len(v),
                median_stop=g.stop_min.median(), median_strike_detected=v.strike_min.median(),
                median_first_loss_detected=g.own_loss_min.dropna().median(),
                with_forecast=(v.first_side>0).sum(), retraced=v.retraced.sum(),
                returned=v.returned.sum(), crossed=v.crossed.sum(),
                paired_first=len(p), close_opposite_first=(p.first_delta*p.actual<0).sum(),
                close_flat=p.actual.eq(0).sum(), close_same_first=(p.first_delta*p.actual>0).sum()))
    return pd.DataFrame(rows)


def earlier(d):
    # Earlier feed snapshots are separately sourced. Never use the fields in filtering or forecasts.
    a = pd.read_csv('data/forward/lines.csv')
    a.espn_id = pd.to_numeric(a.espn_id, errors='coerce')
    a = a[a.observed.eq('pre_tip') & a.provider.isin(['DraftKings','Draft Kings'])].copy()
    a['stamp'] = pd.to_datetime(a.obs_ts_utc, utc=True, format='mixed')
    a = a.drop(columns='observed').merge(d[['espn_id','observed','opening','price1','price2','side','mag']])
    e = a[a.stamp < a.observed].sort_values('stamp').drop_duplicates('espn_id',keep='last')
    assert len(e) == d.earlier_espn.sum()
    rows = []
    for cut in CUTS:
        g, v = d[d.mag >= cut], e[e.mag >= cut].dropna(subset=['open_total','total'])
        rows.append(dict(threshold=cut,n=len(g),basket_before_all=g.before_all.sum(),
            prior_peer=g.prior_peer.sum(), recent_delivery=g.recent_delivery.sum(),
            provider_age_median_s=g.age.median(), provider_age_p90_s=g.age.quantile(.9),
            earlier_espn=g.earlier_espn.sum(), earlier_comparable=len(v),
            earlier_espn_already_moved=(v.open_total!=v.total).sum(),
            earlier_espn_to_dk_strike_changed=(v.total!=v.opening).sum(),
            earlier_espn_to_dk_price_changed=((v.over_odds!=v.price1)|(v.under_odds!=v.price2)).sum(),
            median_earlier_lead_min=(v.observed-v.stamp).dt.total_seconds().median()/60,
            reported_open_known=g.reported_open.count(),
            reported_open_disagrees=(g.reported_open.notna() & ~g.same_open).sum()))
    return pd.DataFrame(rows)


def run():
    OUT.mkdir(exist_ok=True,parents=True)
    d = load()
    s,z = replay(d)
    describe(s).to_csv(OUT/'microstructure.csv',index=False)
    earlier(d).to_csv(OUT/'before.csv',index=False)
    books, latency = [], []
    for (book,h),g in z.groupby(['venue','minutes']):
        books.append(dict(book=book,minutes=h,initial_universe=len(d),
                          exact_per_universe=g.exact.sum()/len(d), **retention(g)))
        if book == DK:
            for axis,name,b in cuts(economics(g)):
                latency.append(dict(minutes=h,axis=axis,group=name,**retention(b),**values(b)))
    pd.DataFrame(books).to_csv(OUT/'books.csv',index=False)
    pd.DataFrame(latency).to_csv(OUT/'latency.csv',index=False)


if __name__ == '__main__':
    run()
