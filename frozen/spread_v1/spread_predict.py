"""FROZEN spread model v1 scorer.  signal = predicted (final margin - closing spread margin) for
team2, in points, centred.  Rule under test: back team2 against the spread if signal >= +1.0,
back team1 if signal <= -1.0, otherwise no lean."""
import json
import os

import numpy as np
import pandas as pd

from spread_features import spread_features

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = json.load(open(os.path.join(HERE, "model.json")))


def score(g):
    """g: one row per game with the pregame columns in MODEL_CARD.md.
    Returns DataFrame[signal, side]; signal is NaN if any input is missing; side is 'team2', 'team1' or ''."""
    F = spread_features(g, MODEL["lgm"])[MODEL["features"]]
    z = (F - pd.Series(MODEL["mean"])) / pd.Series(MODEL["sd"])
    sig = pd.Series(z.values @ np.array([MODEL["coef"][c] for c in MODEL["features"]]), index=g.index)
    sig[F.isna().any(axis=1)] = np.nan
    th = MODEL["threshold"]
    return pd.DataFrame({"signal": sig, "side": np.where(sig >= th, "team2", np.where(sig <= -th, "team1", ""))})
