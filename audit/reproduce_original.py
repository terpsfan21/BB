"""Step 1: rerun the ORIGINAL builder and the ORIGINAL study, untouched, on today's inputs, and
reconcile with the published numbers.  Outputs go to private audit paths only."""
import importlib
import io
import contextlib

import numpy as np
import pandas as pd

from common import PRIV, ORIG_SPREADS, ROOT

import build_spreads as B
import spread_study as S
import spread_factors_study as F


def rerun_builder():
    B.OUT = PRIV / "closing_spreads_original_rerun.parquet"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        B.main()
    (PRIV / "original_builder_stdout.txt").write_text(buf.getvalue())
    a, b = pd.read_parquet(ORIG_SPREADS), pd.read_parquet(B.OUT)
    same = a.shape == b.shape and a.sort_values(["season", "muid"]).reset_index(drop=True).equals(
        b.sort_values(["season", "muid"]).reset_index(drop=True))
    print(f"original builder rerun identical to stored table: {same} ({len(a)} vs {len(b)} rows, "
          f"{a.market_margin.notna().sum()} vs {b.market_margin.notna().sum()} with a spread)")
    return same


def scored(spreads_path, variant="C"):
    """The original study's walk-forward scoring, reproduced with its own functions."""
    S.SPREADS = spreads_path
    spreads = S.load()
    spreads = spreads[~spreads.suspect]
    cols = ["season", "muid", "t1_tm_adjt", "t2_tm_adjt", "t1_ret_min", "t2_ret_min", "t1_new_coach", "t2_new_coach"]
    games = pd.read_parquet(ROOT / "data/processed/games.parquet")
    games = games[[c for c in games.columns if c in cols or "_s_" in c]]
    keep = ["season", "muid", "date", "actual", "market_margin", "cover", "torvik", "sbr_margin", "cbbd_margin", "spread_source"]
    g = spreads[keep].merge(games, on=["season", "muid"]).reset_index(drop=True)
    g["home_err"] = g.actual - g.market_margin
    fav = np.where(g.market_margin >= 0, 1.0, -1.0)
    g["fav_err"], g["fav"] = g.home_err * fav, fav
    if variant == "C":
        feats = F.signed_features(g)
        frame = pd.concat([g[keep + ["home_err", "fav"]], feats], axis=1).dropna(subset=list(feats.columns))
        out = F.walk(frame, list(feats.columns), "home_err")
        out["side"] = np.sign(out.signal)
    else:
        feats = F.model_features(g, F.V1["lgm"])[F.V1["features"]]
        frame = pd.concat([g[keep + ["home_err", "fav_err", "fav"]], feats], axis=1).dropna(subset=list(feats.columns))
        out = F.walk(frame, list(feats.columns), "home_err" if variant == "A" else "fav_err")
        out["side"] = np.sign(out.signal) * (1 if variant == "A" else out.fav)
    out["result"] = out.cover * out.side
    return out[keep + ["fav", "signal", "side", "result"]]


if __name__ == "__main__":
    rerun_builder()
    pub = {0.5: (9616, 8734), 1.0: (3621, 3068), 1.5: (1006, 811)}
    for v in "ABC":
        s = scored(ORIG_SPREADS, v)
        s.to_parquet(PRIV / f"orig_scored_{v}.parquet", index=False)
        for cut in (0.5, 1.0, 1.5):
            r = s[s.signal.abs() >= cut]
            w, l, p = (r.result > 0).sum(), (r.result < 0).sum(), (r.result == 0).sum()
            note = f"  published {pub[cut]}  match={ (w, l) == pub[cut]}" if v == "C" else ""
            print(f"{v} {cut}: {w}-{l}-{p} {100 * w / (w + l):.2f}%{note}")
    s = pd.read_parquet(PRIV / "orig_scored_C.parquet")
    r = s[(s.signal.abs() >= 1) & (s.season == 2026)]
    print("C 2025-26 at 1+:", (r.result > 0).sum(), (r.result < 0).sum(), "published 471-484")
