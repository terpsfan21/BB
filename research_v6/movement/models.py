"""Distributions of the opening-to-closing move, refitted every Monday on embargoed games. See PLAN.md for the list."""
import numpy as np
import pandas as pd
from scipy.special import expit
from research_v4.distribution import GRID, count
from research_v5.study.candidates import cell, cells, pmf_table
from research_v5.study.data import EMBARGO

CAP = 1100                      # latest same-season games used, inherited from V4
KAPPAS = (100, 300, 1000)       # weight of earlier seasons, in games; tuned on earlier seasons only
LIGHT = 300                     # weight of earlier seasons in E2, the same as in V4
GRID_PRIOR = 30                 # the grid is mechanical, so it is learned fast
STEPS = (1, 2, 3, 5)            # size steps after "moved"
STAGED = {'Sa': '', 'Sb': 'gap grid stage', 'Sc': 'gap grid stage price', 'Sd': 'stage'}      # extra inputs beside V4
PLANNED = ('Sa', 'Sb', 'Sc')    # Sd and E2 were added after the first results, see PLAN.md
SIZE = GRID[31:]                # .5 to 15
SHAPE_BIN = np.digitize(SIZE, STEPS)


def rounded(y):
    return np.rint(2*np.clip(y, -15, 15))/2


def designs(d, uses):
    """Inputs for each kind of step: moved, up given moved, size of an up move (1) and of a down move (-1). Fixed scales."""
    v, gap = d.V4.to_numpy(float)/2, (d.V3-d.V4).to_numpy(float)
    whole, early = (d.open_total % 1 == 0).to_numpy(float), d.month.isin([11, 12]).to_numpy(float)
    s, one = 50*d.sk.fillna(0).to_numpy(float), np.ones(len(d))
    equal = np.where(d.sk.notna(), (d.open_over == d.open_under)-.5, 0.)
    out = {'move': dict(v4=[one, abs(v)], gap=[abs(gap)], grid=[whole], stage=[early], price=[abs(s), equal]),
           'up': dict(v4=[one, v], gap=[gap], price=[s])}
    for g in (1, -1):
        out[g] = dict(v4=[one, g*v], gap=[g*gap], grid=[whole], stage=[early], price=[g*s, equal])
    return {k: np.column_stack(sum([c for n, c in x.items() if n in ['v4', *uses.split()]], [])) for k, x in out.items()}


def steps(r):
    """(design, rows that reach the step, outcome) for every logit, in order."""
    out = [('move', np.ones(len(r), bool), r != 0), ('up', r != 0, r > 0)]
    for g in (1, -1):
        for lo, hi in zip((.5, *STEPS), STEPS):
            out.append((g, g*r >= lo, g*r >= hi))
    return out


def logit_map(x, y, b0, precision):
    """Logistic coefficients with a normal prior centred on b0."""
    b = b0.copy()
    for _ in range(50):
        p = expit(x@b)
        step = np.linalg.solve((x*(p*(1-p))[:, None]).T@x+precision, x.T@(y-p)-precision@(b-b0))
        b += step.clip(-2, 2)
        if np.abs(step).max() < 1e-9:
            break
    return b


def earlier(x, r):
    """Coefficients and information per slate game from all earlier seasons, one pair per step."""
    out = []
    for k, m, t in steps(r):
        z = x[k][m]
        b = logit_map(z, t[m].astype(float), np.zeros(z.shape[1]), np.eye(z.shape[1]))
        p = expit(z@b)
        out.append((b, (z*(p*(1-p))[:, None]).T@z/len(r)))
    return out


def shapes(old, new):
    """Share of each half-point size inside its bin."""
    c0, c1 = (np.bincount((2*abs(r[r != 0])).astype(int), minlength=31)[1:].astype(float) for r in (old, new))
    out = np.zeros((len(STEPS)+1, len(SIZE)))
    for j in range(len(out)):
        m = SHAPE_BIN == j
        c = GRID_PRIOR*(c0[m]+.01)/(c0[m]+.01).sum()+c1[m]
        out[j, m] = c/c.sum()
    return out


def staged(x, new, past, r, prior, kappa, shape):
    """Predicted distribution for rows `new` after updating every step on rows `past`."""
    prob, past_steps = [], steps(r[past])
    for i, ((k, m, t), (b0, info)) in enumerate(zip(past_steps, prior)):
        grid_step = i in (2, 2+len(STEPS))
        rows = past[m]
        b = logit_map(x[k][rows], t[m].astype(float), b0, (GRID_PRIOR if grid_step else kappa)*info+np.eye(len(b0)))
        prob.append(expit(x[k][new]@b))
    p = np.zeros((len(new), len(GRID)))
    p[:, 30] = 1-prob[0]
    for g, part, q in ((1, prob[1], prob[2:2+len(STEPS)]), (-1, 1-prob[1], prob[2+len(STEPS):])):
        reach = np.column_stack([np.ones(len(new)), np.cumprod(q, 0).T, np.zeros(len(new))])
        size = (reach[:, :-1]-reach[:, 1:])@shape*(prob[0]*part)[:, None]
        if g > 0:
            p[:, 31:] = size
        else:
            p[:, :30] = size[:, ::-1]
    return p, prob[0], prob[1]


def grid_correction(p, expected, trailing, strength=50):
    """Rescale unchanged, half-point and whole-point moves to the shares seen in embargoed games."""
    kind = np.where(GRID == 0, 0, np.where(GRID % 1 != 0, 1, 2))
    e, o = (np.bincount(kind, c, 3) for c in (expected, trailing))
    ratio = (o+strength*e)/(o.sum()+strength)/e
    q = p*ratio[kind]
    return q/q.sum(1, keepdims=True)


def groups(d):
    return d.groupby(['book', 'season']).indices


def folds(d, ix):
    """Each Monday week of one book-season with the rows it may learn from."""
    monday, date = d.monday.to_numpy()[ix], d.date.to_numpy()[ix]
    for w in np.unique(monday):
        cut = np.datetime64(pd.Timestamp(w)-EMBARGO)
        past = ix[date < cut][-CAP:]                    # rows are already in date order
        assert not len(past) or d.date.to_numpy()[past].max() < cut
        yield w, ix[monday == w], past


def walk(d, targets, kappas=KAPPAS):
    """Forecast distributions for the target book-seasons: {model: rows x grid}, plus the literal three-part mean."""
    season, y, v4 = d.season.to_numpy(), d.move_actual.to_numpy(float), d.V4.to_numpy(float)
    r = rounded(y)
    x = {k: designs(d, uses) for k, uses in STAGED.items()}
    names = ['base', 'E0', 'E1', 'E2', *[(k, c) for k in STAGED for c in kappas]]
    out = {k: np.full((len(d), len(GRID)), np.nan) for k in names}
    out.update({('L', c): np.full(len(d), np.nan) for c in kappas})
    log, memo, index = [], {}, groups(d)
    for book, year in targets:
        if year not in memo:
            old = np.flatnonzero(season < year)
            xo = {k: {j: z[old] for j, z in x[k].items()} for k in STAGED}
            size0 = {}
            for g in (1, -1):
                m = g*r[old] > 0
                z = xo['Sb'][g][m]
                size0[g] = z.T@z/len(old), z.T@abs(y[old][m])/len(old)
            memo[year] = old, {k: earlier(xo[k], r[old]) for k in STAGED}, size0, cells(v4[old], y[old])
        old, prior, size0, table0 = memo[year]
        n0 = count(y[old])
        for w, new, past in folds(d, index[book, year]):
            trailing = count(y[past])
            c = n0*min(1, CAP/n0.sum())+trailing+.05
            out['base'][new] = c/c.sum()
            here = cells(v4[past], y[past])
            out['E2'][new] = pmf_table(table0*LIGHT/len(old), here)[cell(v4[new])]
            table = pmf_table(table0, here)
            out['E0'][new] = table[cell(v4[new])]
            out['E1'][new] = (grid_correction(out['E0'][new], table[cell(v4[past])].mean(0), trailing)
                              if len(past) else out['E0'][new])
            shape = shapes(r[old], r[past])
            for k in STAGED:
                for c in kappas:
                    out[k, c][new], moves, up = staged(x[k], new, past, r, prior[k], c, shape)
                    if k == 'Sb':
                        part = {}
                        for g in (1, -1):
                            m = past[g*r[past] > 0]
                            z = x[k][g]
                            beta = np.linalg.solve(z[m].T@z[m]+c*size0[g][0]+np.eye(z.shape[1])*.01,
                                                   z[m].T@abs(y[m])+c*size0[g][1])
                            part[g] = (z[new]@beta).clip(.5, 15)
                        out['L', c][new] = moves*(up*part[1]-(1-up)*part[-1])
            log.append(dict(book=book, season=year, week=pd.Timestamp(w), games=len(new), earlier_rows=len(old),
                            earlier_last_season=int(season[old].max()), embargoed_rows=len(past),
                            last_label=d.date.iloc[past].max() if len(past) else pd.NaT))
    return out, pd.DataFrame(log)


def median(p):
    """Smallest grid value with at least half the mass. NaN where there is no forecast."""
    return np.where(np.isfinite(p[:, 0]), GRID[(p.cumsum(1) < .5-1e-12).sum(1).clip(max=len(GRID)-1)], np.nan)


EVENTS = {'moved': GRID != 0, **{f'abs{k}': abs(GRID) >= k for k in (1, 2, 3)},
          **{f'{n}{k}': g*GRID >= k for n, g in (('up', 1), ('down', -1)) for k in (1, 2, 3)}}


def up_given_moved(p):
    a, b = p[:, 31:].sum(1), p[:, :30].sum(1)
    return a/(a+b)
