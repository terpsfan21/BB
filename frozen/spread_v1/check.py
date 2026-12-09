"""Regression test: the frozen spread code must reproduce the stored training signals from the
committed dataset.  Run: python frozen/spread_v1/check.py"""
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
import spread_predict as SP  # noqa: E402

g = pd.read_parquet(os.path.join(ROOT, "data", "processed", "games.parquet"))
ref = pd.read_parquet(os.path.join(HERE, "train_signals.parquet"))
got = g[["muid", "season"]].assign(signal=SP.score(g).signal.values)
d = ref.merge(got, on=["muid", "season"]).eval("signal - signal_in_sample").abs()
print(f"training signals: n={len(ref)} max abs diff={d.max():.2e}")
assert len(d) == len(ref) and d.max() < 1e-6
print("frozen spread_v1 OK")
