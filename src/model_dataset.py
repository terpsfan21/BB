"""One table for building the next model version: every scored game, not only the bets.

    python src/model_dataset.py [out.csv]        default data/raw/model_data.csv (not committed)

One row per game, from the latest prediction logged before tip: both frozen signals, both sets of inputs as they stood then
(logged, or rebuilt and proven; in_t_* totals, in_s_* spread, standardized with the frozen means and SDs), DraftKings lines, the final score, and the
quantities the models predict (final minus closing line).  Reads logs only.  V1 is never changed by this: a new version is
trained on this and past seasons, frozen, and then judged only on games played after that."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import actual_results as A          # noqa: E402
from integrity import records as R  # noqa: E402

KEYS = ["muid", "run_ts_utc", "kind"]


def latest(model, fwd):
    d = R.select(model, pd.read_csv(fwd / R.MODELS[model]["log"], dtype=str))
    return d[d.record == "latest_pretip"].set_index("muid")


def inputs(path, prefix, rebuilt):
    """Inputs saved at the time, then rebuilt ones that reproduce the logged signal exactly (rebuild_inputs.py).  `source` says which."""
    parts = [pd.read_csv(path).assign(source="logged")] if path.exists() else []
    if rebuilt.exists():
        r = pd.read_csv(rebuilt)
        parts.append(r[r.check == "EXACT"].drop(columns=["check", "logged_signal", "rebuilt_signal"]).assign(source="rebuilt"))
    parts = [x for x in parts if len(x)]
    if not parts:
        return None
    d = pd.concat(parts, ignore_index=True)
    d = d[d.kind == "prospective"].drop_duplicates(["muid", "run_ts_utc"])
    return d.drop(columns=["model", "season"]).rename(columns=lambda c: c if c in KEYS else prefix + c)


def build(fwd=A.FWD):
    t, s = latest("totals_v1", fwd), latest("spread_v1", fwd)
    fin, info = A.scores(fwd)
    d = t[["game_day", "team1_away", "team2_home", "neutral", "tip_utc", "espn_id", "run_ts_utc", "ratings_snapshot", "signal"]].rename(
        columns={"game_day": "game_date", "team1_away": "away", "team2_home": "home", "signal": "total_signal", "run_ts_utc": "logged_utc"})
    d["spread_signal"], d["spread_logged_utc"] = s.signal, s.run_ts_utc
    ln = pd.read_csv(fwd / "lines.csv", dtype={"espn_id": str})
    post = ln[(ln.observed == "post_game") & ln.provider.isin(A.DK)].drop_duplicates("espn_id", keep="last").set_index("espn_id")
    d["open_total"], d["close_total"] = d.espn_id.map(post.open_total), d.espn_id.map(post.close_total)
    sp = A.closing_spreads(fwd)[0]
    d["open_home_spread"], d["close_home_spread"] = pd.to_numeric(sp.open_home_point), pd.to_numeric(sp.close_home_point)
    d["away_pts"], d["home_pts"] = (d.index.map(lambda g, i=i: fin.get(g, (np.nan, np.nan))[i]).astype(float) for i in (0, 1))
    d.loc[d.index.isin(info["void"]), ["away_pts", "home_pts"]] = np.nan
    d["total_error"] = d.away_pts + d.home_pts - d.close_total                    # what the totals model predicts
    d["margin_error"] = d.home_pts - d.away_pts + d.close_home_spread             # what the spread model predicts
    d = d.reset_index()
    for path, again, prefix, when in (("prediction_inputs.csv", "rebuilt_inputs_totals.csv", "in_t_", "logged_utc"), ("spread_prediction_inputs.csv", "rebuilt_inputs_spread.csv", "in_s_", "spread_logged_utc")):
        x = inputs(fwd / path, prefix, fwd / again)
        if x is not None:
            d = d.merge(x.drop(columns="kind").rename(columns={"run_ts_utc": when}), on=["muid", when], how="left", validate="one_to_one")
    return d.sort_values(["game_date", "muid"])


def coverage(d):
    """Games usable for each model: finished, with a closing line, and with the inputs saved."""
    has = lambda p: d[[c for c in d if c.startswith(p)]].notna().all(axis=1) if any(c.startswith(p) for c in d) else pd.Series(False, d.index)
    return {"totals": {"result_and_line": int(d.total_error.notna().sum()), "with_inputs": int((d.total_error.notna() & has("in_t_")).sum())},
            "spread": {"result_and_line": int((d.margin_error.notna() & d.spread_signal.notna()).sum()), "with_inputs": int((d.margin_error.notna() & has("in_s_")).sum())}}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else A.ROOT / "data/raw/model_data.csv"
    d = build()
    out.parent.mkdir(parents=True, exist_ok=True)
    d.to_csv(out, index=False)
    print(f"{len(d)} games, {d.shape[1]} columns -> {out}; usable: {coverage(d)}")
