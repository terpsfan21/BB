"""The permanent prediction store: every scored game from every run, both models, qualifying or not.

data/forward/prediction_store/<YYYY-MM>.jsonl, append-only, each row chained to the one before it (records.AppendOnly).
`python3 src/integrity/store.py backfill` copies the existing logs in once; `append_new()` runs after every prediction run."""
import sys
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integrity import health, quotes, records as R  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = "primary-v1"


def clean(v):
    return None if v is None or (isinstance(v, float) and v != v) or v == "nan" else v


def rows(fwd, frozen=ROOT / "frozen"):
    """Store rows for everything in the logs, oldest first."""
    fwd = Path(fwd)
    inputs = {}
    p = fwd / "prediction_inputs.csv"
    if p.exists():
        d = pd.read_csv(p)
        keys = ["model", "season", "muid", "run_ts_utc", "kind"]
        cols = [c for c in d.columns if c not in keys]
        inputs = {(r["muid"], r["run_ts_utc"]): R.feature_hash({c: r[c] for c in cols}) for r in d.to_dict("records")}
    src = {}
    p = fwd / "ratings_sources.csv"
    if p.exists():
        src = {(r.run_ts_utc, r.ratings_snapshot): r.source for r in pd.read_csv(p, dtype=str).itertuples()}
    out = []
    for model, cfg in R.MODELS.items():
        h, _ = R.folder_hash(Path(frozen) / Path(cfg["folder"]).name)
        log = health.label(pd.read_csv(fwd / cfg["log"], dtype=str))
        for r in log.itertuples():
            ev = quotes.event_id(r.espn_id, r.muid)
            sig = float(r.signal)
            side = R.side_of(model, sig)
            tip = clean(r.tip_utc)
            out.append({"prediction_id": R.prediction_id(model, ev, r.run_ts_utc, h), "event_id": ev, "gid": r.muid, "away": r.team1_away, "home": r.team2_home, "neutral": int(float(r.neutral)),
                        "model": model, "frozen_model_sha256": h, "predicted_utc": r.run_ts_utc, "kind": r.kind, "scheduled_tip_utc": tip, "game_date": r.game_date,
                        "ratings_snapshot": clean(r.ratings_snapshot), "ratings_source": src.get((r.run_ts_utc, r.ratings_snapshot), "timemachine"),
                        "box_scores_through": "NOT_RECORDED_BY_THE_LOG", "feature_sha256": inputs.get((r.muid, r.run_ts_utc)) if model == "totals_v1" else None,
                        "signal": round(sig, 6), "threshold": cfg["threshold"], "side": side, "qualifies": side != "",
                        "logged_before_tip": bool(tip and r.run_ts_utc < tip), "data_freshness": r.data_freshness, "snapshot_lag_days": clean(r.snapshot_lag_days), "protocol": PROTOCOL})
    out.sort(key=lambda x: (x["predicted_utc"], x["model"], x["event_id"]))
    return out


def append_new(fwd=ROOT / "data/forward", frozen=ROOT / "frozen"):
    added, stamp = {}, pd.Timestamp.now(tz="UTC")
    for r in rows(fwd, frozen):
        # rows copied in long after the run are marked, so nobody mistakes the store's date for the prediction's date
        late = stamp - pd.Timestamp(r["predicted_utc"]) > pd.Timedelta(hours=3)
        r.update(stored_utc=stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), stored_as="backfill" if late else "live")
        added.setdefault(r["predicted_utc"][:7], []).append(r)
    return {m: R.AppendOnly(Path(fwd) / "prediction_store" / f"{m}.jsonl", "prediction_id").append(x) for m, x in added.items()}


def verify(fwd=ROOT / "data/forward"):
    bad = []
    for p in sorted((Path(fwd) / "prediction_store").glob("*.jsonl")):
        bad += [f"{p.name}: {b}" for b in R.AppendOnly(p, "prediction_id").verify()]
    return bad


if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        problems = verify()
        print("\n".join(problems) or "prediction store: chain intact")
        raise SystemExit(1 if problems else 0)
    print("prediction store rows added:", append_new())
