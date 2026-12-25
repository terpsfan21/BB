"""Rebuild every table: python -m research_v5.study.run"""
import time
from .data import OUT, RESULTS, attach_v4, check_v4, load
from .candidates import build
from .metrics import Frame


def frames_from(out):
    out = out.assign(index_in_build=range(len(out)))
    return [Frame(b) for _, b in out.groupby(['book', 'season'])]


def scorer_parity(out):
    """The frozen scorer must return exactly the V5A forecast and the 'both at least 1 point' picks."""
    from .agreement import sides
    from .freeze import PATH
    from .scorer import load as load_scorer
    score = load_scorer(PATH)
    want = sides(out.V3, out.V4)['3'] != 0
    for r, q in zip(out.itertuples(), want):
        x = score(r.V3, r.V4, {'quote': {'point': r.open_total, 'price1': r.open_over, 'price2': r.open_under},
                               'state': {'historical': True}})
        assert abs(x['movement']-r.V5A) < 1e-12 and x['qualifies'] == q
        assert not q or abs(x['movement']) >= 1
    return len(out)


def main():
    from . import agreement, compare, freeze, gate, leakage, movement, registry
    start = time.time()

    def note(x):
        print(f'{time.time()-start:6.1f}s  {x}', flush=True)
    OUT.mkdir(exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    d = attach_v4(load())
    note(f'V4 replay matches the stored forecast to {check_v4(d):.1e}')
    out, log, pmf = build(d)
    out.to_parquet(OUT/'predictions.parquet', index=False)      # private: one row per game
    log.to_csv(RESULTS/'weekly_parameters.csv', index=False, float_format='%.6g')
    frames = frames_from(out)
    g = gate.run(frames)
    print(g.to_string(index=False))
    note('gate passed')
    a, at, _ = agreement.run(frames, log)
    note('agreement tables')
    c, ct, cm = compare.run(frames)
    note('candidate comparison')
    dist, _ = movement.run(frames, d, pmf)
    note('distribution scores')
    dates, shuffle = leakage.run(d, log)
    note('leakage checks')
    model = freeze.run(d)
    note(f"frozen rule {model['version']} {model['sha256'][:12]} matches on {scorer_parity(out)} games")
    registry.run(g, a, at, c, ct, cm, dist, dates, shuffle)
    note('registry written')


if __name__ == '__main__':
    main()
