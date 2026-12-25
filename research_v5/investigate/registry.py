"""Append-ready registry rows. Every number is read back from the saved tables."""
import pandas as pd
from .common import OUT

FIELDS = ['id', 'question', 'data', 'seasons', 'method', 'parameters', 'result', 'status', 'n_variants']
DK = ('DraftKings', 2024), ('DraftKings', 2026)


def write():
    t = {f.stem: pd.read_csv(f) for f in OUT.glob('*.csv')}

    def at(name, col, book='DraftKings', season=2026, **k):
        q = t[name]
        if 'book' in q and book:
            q = q[q.book.eq(book)]
        if 'season' in q and season:
            q = q[q.season.eq(season)]
        for a, b in k.items():
            q = q[q[a].eq(b)]
        if len(q) != 1:
            raise ValueError(f'{name} {col} {k}: {len(q)} rows')
        return q[col].iloc[0]

    pair = lambda name, col, f='{:.3f}', **k: ' -> '.join(f.format(at(name, col, *s, **k)) for s in DK)
    dec = lambda m, c: at('decomposition', 'points', None, None, model=m, component=c)
    live = t['live'].set_index('panel')
    fields = live.index[live.index.str.contains('ESPN open field')][0]
    nature = t['live_nature'].set_index('measure').value
    arch, both = 'ESPN explicit open/close archive', '2024;2026 (DK), 2024-2026 (ESPN BET)'
    rows = [
        ('gate', 'Do the headline accuracies and signal counts reproduce?', arch, both, 'Rescore V3 and V4; rebuild V4 with a separate updater',
         'tolerance 1e-9', f"V3 {pair('gate','acc_V3','{:.4f}')}; V4 {pair('gate','acc_V4','{:.4f}')}; 2026 signals {at('gate','signals_V3')} and {at('gate','signals_V4')}", 'confirmed', 2),
        ('opener-method', 'Did the opener definition change between seasons?', arch + ' and CBBD', '2017-2026', 'Opener distribution, grid, juice and quality against final totals',
         'none', f"half-point openers {pair('openers','half_open','{:.2f}')}; equal juice {pair('openers','juice_equal','{:.2f}')}; r(open, market-free forecast) {pair('openers','r_open_F')}", 'confirmed change; not a placeholder', 3),
        ('absorption', 'Did the forecast get better, or did the close absorb more of it?', arch, '2017-2026', 'Slope of move and of final minus opener on V3',
         'week-block bootstrap', f"absorbed {pair('opener_quality','absorbed','{:.2f}')}; r with final minus opener {pair('opener_quality','r_final_minus_open')}", 'confirmed: absorption rose', 10),
        ('book-specific', 'Is the 2026 rise specific to DraftKings?', arch + ' and CBBD Bovada', '2024;2026', 'V3 fold applied to each book\'s own opener on the same fixtures',
         'min 200 games', f"Bovada {at('books','acc','Bovada',2026,source='CBBD'):.3f} vs DK {at('books','dk_same_games','Bovada',2026,source='CBBD'):.3f} on the same games", 'partly', 15),
        ('peer-gap', 'Does V3 only forecast convergence to other openers?', arch + ' and CBBD Bovada', '2024;2026', 'Partial correlation given the peer opener gap',
         'peer clocks unknown', f"partial r {pair('peers','partial_r_move_V3')}", 'rejected as full explanation', 4),
        ('direction-bias', 'Is there a persistent market direction?', arch, both, 'Up share, majority rules, day and week variance components',
         'embargo 7 days', f"majority rule accuracy {pair('baselines','acc',model='majority_season')}; day drift share of variance {pair('drift','share_of_variance',unit='date')}", 'rejected', 5),
        ('half-point', 'Do integer grids lower 2024 accuracy?', arch, both, 'Subset accuracy', 'drop 0.5-point moves',
         f"V3 2024 {at('grid','acc_V3',season=2024,subset='all'):.3f} -> {at('grid','acc_V3',season=2024,subset='drop half-point moves'):.3f} without 0.5-point moves", 'confirmed, partial', 10),
        ('source-fields', 'Swapped, duplicated or missing fields?', arch + ' vs CBBD', both, 'Field audit', 'none',
         f"swapped pairs 2026 {int(at('source','swapped'))}; duplicates {int(at('source','duplicate_book_rows'))}; V3 on CBBD labels {at('source','acc_V3_cbbd_labels'):.3f}", 'rejected', 5),
        ('vintage', 'Do rating snapshots contain the game being forecast?', 'Torvik dated ratings', '2021-2026', 'Rating change against previous, own and next game surprises',
         'Spearman', f"2026 scoring rating: previous {at('vintage','r_change_with_previous_game',None,rating='adjusted scoring'):.3f}, own {at('vintage','r_change_with_own_game',None,rating='adjusted scoring'):.3f}", 'rejected', 2),
        ('lags', 'Does the rise vanish with staler ratings?', arch, both, 'Rebuild at 1-14 day lags', '1,2,4,7,10,14',
         f"V3 at 14 days {pair('lags','V3_acc',lag_days=14)}; at 4 days {pair('lags','V3_acc',lag_days=4)}", 'rejected as explanation', 18),
        ('leak-residual', 'Do forecasts predict the final beyond the close?', arch, both, 'Residual correlation with a leaky positive control', '500 within-week shuffles',
         f"V3 r {pair('residual_leak','r',test='V3')}; leaky control {pair('residual_leak','r',test='V3A leaky control minus close')}", 'no leak found', 8),
        ('placebo', 'Is the accuracy reproducible on shuffled labels?', arch, both, 'Label shuffles within week and day; refit on shuffled labels', '2000 shuffles; 20 refits',
         f"V3 2026 {at('placebo','observed',model='V3',test='labels shuffled within date'):.3f} vs {at('placebo','null_mean',model='V3',test='labels shuffled within date'):.3f} within-day null", 'signal is game-level', 8),
        ('move-size', 'How much of the rise is larger moves?', arch, '2024;2026 (DK)', 'Kitagawa/Shapley standardisation', '6 move bins',
         f"size {dec('V3','size'):.1f}, direction {dec('V3','direction'):.1f}, coverage {dec('V3','coverage'):.1f}, remaining {dec('V3','remaining alignment'):.1f} of {dec('V3','total rise'):.1f} points (V3); remaining {dec('V4','remaining alignment'):.1f} of {dec('V4','total rise'):.1f} (V4)", 'partial explanation', 6),
        ('selection', 'Does game coverage explain the rise?', arch, both, 'Coverage and stratum accuracy', '12 strata',
         f"coverage {pair('selection','coverage','{:.2f}',stratum='all')}; 2024 from Nov 24 {at('selection','acc_V3',season=2024,stratum='from Nov 24'):.3f}", 'rejected', 12),
        ('matching', 'Are openers attached to wrong games?', arch, both, 'Outliers, peer disagreement, rematches, tip dates', 'move > 8',
         f"moves over 8 {pair('matching','moves_over_8','{:.0f}')}; V3 without them {pair('matching','acc_V3_no_outliers')}", 'rejected', 7),
        ('market-only', 'How far does a rule without basketball data get?', arch, both, 'Opener, juice, in-season drift and team drift', 'embargo 7, prior 300, team prior 25',
         f"persist {pair('baselines','acc',model='persist')}; V3 {pair('baselines','acc',model='V3')}; V4 {pair('baselines','acc',model='V4')}", 'large part of rise', 12),
        ('basketball-gain', 'Is there information beyond the market-only rule?', arch, both, 'Paired gains and within-day partial rank correlation', '4000 week-block draws',
         f"V3 partial day rho {pair('within_day','day_rho_given_persist',model='V3')}; accuracy after week demeaning {pair('within_day','acc_demeaned_week',model='V3')}", 'confirmed for the closing line', 21),
        ('stability', 'Are team adjustments stable?', arch, both, 'Monthly V4 minus V3 and half-season persistence', 'min 6 games per half',
         f"V4 minus V3 {pair('stability','V4_minus_V3','{:.1f}',month='all')} points; persistence of V3 team error {pair('teams','value','{:.2f}',measure='half-season persistence of team mean V3 error')}", 'stable, small', 8),
        ('live-opener', 'Is the ESPN open field the first live number?', 'Two-minute live feed, inspected development data', '2027 (Dec 9-22, 2026)', 'First DK total against ESPN open field', 'none',
         f"equal in {nature.iloc[1]:.3f} of {int(nature.iloc[0])} games, {nature['median hours from first number to tip']:.1f} h before tip", 'confirmed for 2027 only', 2),
        ('live-signal', 'Does the market-free gap still predict DK moves live?', 'Two-minute live feed, inspected development data', '2027 (Dec 9-22, 2026)', 'Same V3A projection and window as the archive', '14-day windows',
         f"r {live.loc[fields,'r_move_v3a_gap']:.3f} live vs {live.loc['DraftKings 2026 archive, Dec 9-22','r_move_v3a_gap']:.3f} in the same 2026 window", 'warning: weaker than any 14-day DraftKings 2026 window; V3 and V4 themselves not scored live', 3)]
    r = pd.DataFrame([('v5i-' + a[0], *a[1:]) for a in rows], columns=FIELDS)
    r.to_csv(OUT.parent/'registry_rows.csv', index=False)
    return len(r)
