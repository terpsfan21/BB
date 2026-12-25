"""Rebuild every table: python -m research_v5.investigate.run"""
import os
import time
import warnings
for k in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(k, '1')
import numpy as np
import pandas as pd
from . import accuracy, baselines, leakage, live, registry, structure
from .common import SCRATCH, hits, save, sets

HEADLINE = {('DraftKings', 2024): (.6186, .6332, 1290, 1138), ('DraftKings', 2026): (.7437, .7594, 886, 1815)}


def gate(d):
    """Stop unless the archived headline and signal counts reproduce."""
    rows = []
    for k, b in sets(d):
        r = dict(**k, games=len(b), changed=int((b.y != 0).sum()))
        for m in ('V3', 'V4'):
            r['acc_'+m], r['signals_'+m] = np.nanmean(hits(b.y, b[m])), int((b[m].abs() >= 1).sum())
        r['V4_rebuild_max_error'] = float(np.abs(baselines.update(b, b.V3) - b.V4).max())
        stable = baselines.update(b, b.V3, stable=True)
        r['acc_V4_stable_day_order'], r['signals_V4_stable'] = np.nanmean(hits(b.y, stable)), int((np.abs(stable) >= 1).sum())
        want = HEADLINE.get((k['book'], k['season']))
        if want and (round(r['acc_V3'], 4), round(r['acc_V4'], 4), r['signals_V3'], r['signals_V4']) != want:
            raise SystemExit(f'headline not reproduced for {k}: {r}')
        if r['V4_rebuild_max_error'] > 1e-9:
            raise SystemExit(f'V4 not reproduced for {k}')
        rows.append(r)
    return save('gate', rows, 14)


def main():
    warnings.filterwarnings('ignore', category=RuntimeWarning)
    start = time.time()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    for f in SCRATCH.glob('*.parquet'):
        f.unlink()
    baselines.run()
    d = pd.read_parquet(SCRATCH/'panel.parquet')
    print(gate(d).to_string(), flush=True)
    for m in (structure, accuracy, live, leakage):
        m.run(d)
        print(m.__name__.split('.')[-1], round(time.time()-start), 's', flush=True)
    print(registry.write(), 'registry rows')


if __name__ == '__main__':
    main()
