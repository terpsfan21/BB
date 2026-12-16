"""Shared paths and helpers for the spread v1 audit.  Research only: nothing here touches frozen/."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PRIV = ROOT / "data/raw/audit"              # private, git-ignored game-level outputs
ORIG_SPREADS = PRIV / "closing_spreads_ORIGINAL.parquet"
for p in (str(SRC), str(ROOT / "frozen/v1")):
    if p not in sys.path:
        sys.path.insert(0, p)
BREAK_EVEN = 110 / 210


def record(result, dates, n_boot=2000, seed=7, price=-110):
    """result: +1 win, -1 loss, 0 push per bet.  Date-clustered bootstrap for win rate and ROI.
    Win rate excludes pushes; ROI divides by every stake, pushes included."""
    result = np.asarray(result, dtype=float)
    w, l, p = int((result > 0).sum()), int((result < 0).sum()), int((result == 0).sum())
    out = dict(bets=w + l + p, wins=w, losses=l, pushes=p)
    if w + l == 0:
        return out
    pay = 100 / abs(price) if price < 0 else price / 100
    units = w * pay - l
    out.update(pct=100 * w / (w + l), units=units, roi=100 * units / (w + l + p))
    d = pd.DataFrame({"w": result > 0, "l": result < 0, "p": result == 0}).groupby(np.asarray(dates)).sum()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), (n_boot, len(d)))
    bw, bl, bp = d.w.values[idx].sum(1), d.l.values[idx].sum(1), d.p.values[idx].sum(1)
    pct = 100 * bw / np.maximum(bw + bl, 1)
    roi = 100 * (bw * pay - bl) / np.maximum(bw + bl + bp, 1)
    out.update(lo=np.percentile(pct, 2.5), hi=np.percentile(pct, 97.5),
               roi_lo=np.percentile(roi, 2.5), roi_hi=np.percentile(roi, 97.5), days=len(d))
    return out


def fmt(r):
    if not r.get("wins", 0) + r.get("losses", 0):
        return f"| {r.get('bets', 0)} | | | | | | |"
    return (f"| {r['bets']:,} | {r['wins']:,}–{r['losses']:,}–{r['pushes']} | {r['pct']:.1f}% | {r['lo']:.1f} to {r['hi']:.1f} | "
            f"{r['units']:+.1f} | {r['roi']:+.1f}% | {r['roi_lo']:+.1f} to {r['roi_hi']:+.1f} |")


HEAD = "| Bets | W–L–P | Win rate | 95% CI | Units | ROI | ROI 95% CI |\n|--:|:--|--:|:--|--:|--:|:--|"
SEASON = lambda s: f"{s - 1}–{str(s)[2:]}"
