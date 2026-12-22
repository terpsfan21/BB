"""Rebuilt model inputs must match what was really used, and wrong data must never pass as verified."""
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import rebuild_inputs as R  # noqa: E402


@pytest.fixture(scope="module")
def season(tmp_path_factory):
    """The real logs through December 21, frozen in time so later data cannot change the result."""
    d = tmp_path_factory.mktemp("fwd")
    for f in ("predictions.csv", "spread_predictions.csv", "prediction_inputs.csv"):
        x = pd.read_csv(R.FWD / f, dtype=str)
        x[x.run_ts_utc < "2026-12-22"].to_csv(d / f, index=False)
    x = pd.read_csv(R.FWD / "box_scores.csv", dtype=str)
    x[(x.date <= "2026-12-20")].to_csv(d / "box_scores.csv", index=False)
    shutil.copytree(R.FWD / "ratings_current", d / "ratings_current")
    return d


@pytest.fixture(scope="module")
def built(season):
    return R.build(season)[0]


def compare(built, season):
    real = pd.read_csv(season / "prediction_inputs.csv").drop_duplicates(["muid", "run_ts_utc"])
    x = built["totals"].merge(real, on=["muid", "run_ts_utc"], suffixes=("", "_real"))
    gap = np.max([np.abs(x[c] - x[c + "_real"]) for c in R.T["features"]], axis=0)
    return x, gap


def test_rebuilt_totals_inputs_match_the_ones_really_used(built, season):
    x, gap = compare(built, season)
    ok = (x.check == "EXACT").values
    assert len(x) == 1824 and ok.sum() >= 1600
    assert np.nanmax(gap[ok]) < 0.05                                                    # in standard deviations


def test_most_spread_rows_reproduce_the_logged_signal(built):
    s = built["spread"]
    ok = s.check == "EXACT"
    assert ok.sum() >= 1800 and (s.rebuilt_signal - s.logged_signal).abs()[ok].max() <= R.TOL


def test_possessions_formula_is_torviks():
    g = pd.read_parquet(ROOT / "data/processed/games.parquet").query("season == 2026").dropna(subset=["poss", "t1_fga"])
    p = sum(g[f"{t}_fga"] - g[f"{t}_oreb"] + g[f"{t}_to"] + .475 * g[f"{t}_fta"] for t in ("t1", "t2")) / 2
    assert (p - g.poss).abs().max() < 1e-4


def test_wrong_box_scores_do_not_pass_as_verified(season, tmp_path):
    """Give Duke's opponents 12 extra three-point tries in every game: Duke's rows must stop being EXACT or still be right."""
    d = tmp_path / "bad"
    shutil.copytree(season, d)
    b = pd.read_csv(d / "box_scores.csv", dtype=str)
    hit = b.opp_id == "150"
    b.loc[hit, "tpa"] = (b.loc[hit, "tpa"].astype(float) + 12).astype(str)
    b.to_csv(d / "box_scores.csv", index=False)
    x, gap = compare(R.build(d)[0], d)
    ok = (x.check == "EXACT").values
    assert hit.sum() > 5 and np.nanmax(gap[ok]) < 0.05


def test_unverified_rows_are_left_out_of_the_model_table(tmp_path):
    import model_dataset as M
    head = dict(model="m", season=2027, run_ts_utc="t", kind="prospective", logged_signal=.1, rebuilt_signal=.1, tempo_diff=.5)
    pd.DataFrame([{**head, "muid": "A", "check": "EXACT"}, {**head, "muid": "B", "check": "NOT_VERIFIED"}]).to_csv(tmp_path / "r.csv", index=False)
    pd.DataFrame([dict(model="m", season=2027, muid="C", run_ts_utc="t", kind="prospective", tempo_diff=.7)]).to_csv(tmp_path / "l.csv", index=False)
    d = M.inputs(tmp_path / "l.csv", "in_", tmp_path / "r.csv")
    assert dict(zip(d.muid, d.in_source)) == {"C": "logged", "A": "rebuilt"}


def test_rating_history_is_saved_once_per_day(tmp_path, monkeypatch):
    import forward_log as F
    monkeypatch.setattr(F, "FWD", str(tmp_path))
    monkeypatch.setattr(F, "RAW", str(tmp_path / "raw"))
    monkeypatch.setattr(F, "dl", lambda *a, **k: False)
    F.save_rating_history()
    F.save_rating_history()
    d = pd.read_csv(tmp_path / "rating_history.csv")
    assert d.groupby("snapshot").team.nunique().min() >= 360 and not d.duplicated(["snapshot", "team"]).any()
