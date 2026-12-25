"""Reproduce the published V3 and V4 DraftKings numbers before anything else runs."""
import pandas as pd
from research_v4.economics import grade, summary
from .metrics import describe
from .data import RESULTS

KNOWN = {('V3', 2024): (.619, 1.733, .0699, None), ('V3', 2026): (.744, 1.760, .0951, 886),
         ('V4', 2024): (.633, 1.697, .0464, None), ('V4', 2026): (.759, 1.637, .0630, 1815)}


def run(frames):
    rows = []
    for f in frames:
        for m in ('V3', 'V4'):
            z = grade(f.d, m)
            q = summary(z[z.pred.abs() >= 1], f.span)
            err = (f.d[m]-f.d.move_actual).abs().mean()
            acc = (f.d[m]*f.d.move_actual)[f.d.move_actual.ne(0)].gt(0).mean()
            side = f.d[m].where(f.d[m].abs() >= 1, 0).pipe(lambda x: (x > 0)*1.-(x < 0)*1.).to_numpy()
            own = describe([f], [side], ci=())
            # Our grader must agree with the V4 module, not only with the rounded report.
            for a, b in [('roi', 'roi'), ('clv', 'signed_clv'), ('accuracy', 'accuracy_changed'),
                         ('price_clv', 'price_clv'), ('median_clv', 'median_clv'), ('n', 'games')]:
                assert abs(own[a]-q[b]) < 1e-9, (m, f.book, f.season, a)
            rec = dict(book=f.book, season=f.season, model=m, games=len(f.d), direction_accuracy=acc, mae=err,
                       signals=q['games'], roi=q['roi'])
            if f.book == 'DraftKings':
                a0, e0, r0, n0 = KNOWN[m, f.season]
                ok = abs(acc-a0) < .00055 and abs(err-e0) < .00055 and abs(q['roi']-r0) < .000055 and n0 in (None, q['games'])
                rec.update(reported_accuracy=a0, reported_mae=e0, reported_roi=r0, reported_signals=n0, reproduced=ok)
                assert ok, rec
            rows.append(rec)
    t = pd.DataFrame(rows)
    t.to_csv(RESULTS/'gate.csv', index=False, float_format='%.6g')
    return t
