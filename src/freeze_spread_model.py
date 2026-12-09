"""Fit and freeze the spread market-error model (kept for the record; do not rerun to overwrite).

Version C of reports/SPREAD_FACTORS_STUDY.md: ridge on 24 signed team-rate differences, target
final margin minus closing spread margin for team2, alpha fixed at the frozen totals model's value.
Needs the private closing-spread table (src/build_spreads.py).
"""
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frozen/spread_v1"
sys.path.insert(0, str(OUT))
from spread_features import spread_features  # noqa: E402

from spread_study import load  # noqa: E402

THRESHOLD = 1.0


def main():
    if (OUT / "model.json").exists():
        raise SystemExit("frozen/spread_v1/model.json already exists: a refit is a new version in a new folder")
    v1 = json.load(open(ROOT / "frozen/v1/model.json"))
    spreads = load()
    spreads = spreads[~spreads.suspect]
    games = pd.read_parquet(ROOT / "data/processed/games.parquet")
    g = spreads[["season", "muid", "actual", "market_margin", "spread_source"]].merge(games, on=["season", "muid"]).reset_index(drop=True)
    f = spread_features(g, v1["lgm"])
    ok = f.notna().all(axis=1)
    g, f = g[ok].reset_index(drop=True), f[ok].reset_index(drop=True)
    y = g.actual - g.market_margin
    mean, sd = f.mean(), f.std()
    x = ((f - mean) / sd).to_numpy()
    beta = np.linalg.solve(x.T @ x + v1["ridge_alpha"] * np.eye(x.shape[1]), x.T @ (y - y.mean()).to_numpy())
    signal = x @ beta
    data = ROOT / "data/processed/games.parquet"
    model = {
        "name": "signed-rates spread market-error ridge", "version": "spread_v1",
        "frozen_on": dt.date.today().isoformat(),
        "trained_at_commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(),
        "training_file_sha256": hashlib.sha256(data.read_bytes()).hexdigest(),
        "target": "(team2 pts - team1 pts) - closing spread margin for team2 (SBR close through 2020-21, CollegeBasketballData median after)",
        "train_seasons": [int(g.season.min()), int(g.season.max())], "n_train": int(len(g)),
        "n_by_source": {k: int(v) for k, v in g.spread_source.value_counts().items()},
        "features": list(f.columns), "mean": mean.to_dict(), "sd": sd.to_dict(),
        "coef": dict(zip(f.columns, beta.tolist())), "target_mean": float(y.mean()),
        "ridge_alpha": v1["ridge_alpha"], "ridge_alpha_source": "frozen/v1 value, not retuned",
        "threshold": THRESHOLD, "lgm": v1["lgm"], "shrink_K": v1["shrink_K"],
        "league_means_per_game": v1["league_means_per_game"],
    }
    json.dump(model, open(OUT / "model.json", "w"), indent=1)
    g[["muid", "season"]].assign(signal_in_sample=signal).to_parquet(OUT / "train_signals.parquet", index=False)
    print(f"froze spread_v1: {len(g):,} games, signal sd {signal.std():.2f}, |signal|>=1: {(abs(signal) >= 1).mean():.1%}")


if __name__ == "__main__":
    main()
