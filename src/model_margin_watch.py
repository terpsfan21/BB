"""Keep the first verified pre-tip margin per game/model and grade it against the final."""
import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("Torvik", "KenPom", "EvanMiya")


def utc_timestamp(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("Forecast timestamps must include a timezone")
    return stamp


def build_margin_watch(paths, results):
    finals = {game["gid"]: game for game in results}
    matchups = {}
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                gid, model = row["gid"], row["model"]
                if model not in MODELS:
                    raise ValueError(f"Unknown forecast model: {model}")
                metadata = {key: row[key] for key in ("gid", "espn_id", "tip_utc", "team", "opponent")}
                uptake = matchups.setdefault(gid, {"game": metadata, "forecasts": {}})
                if uptake["game"] != metadata:
                    raise ValueError(f"Inconsistent matchup details for {gid}")
                tip = utc_timestamp(row["tip_utc"])
                candidate = {key: row[key] for key in ("model", "source", "captured_utc", "note")}
                candidate["margin"] = None
                if row["margin"]:
                    capture = utc_timestamp(row["captured_utc"])
                    if capture >= tip:
                        continue
                    margin = Decimal(row["margin"])
                    if not margin.is_finite():
                        raise ValueError(f"Invalid forecast margin for {gid} / {model}")
                    candidate["margin"] = float(margin)
                old = uptake["forecasts"].get(model)
                has_margin = candidate["margin"] is not None
                if old is None or (has_margin and (old["margin"] is None
                                                     or capture < utc_timestamp(old["captured_utc"]))):
                    uptake["forecasts"][model] = candidate

    output = []
    for gid, watch in matchups.items():
        game = watch["game"]
        final = finals.get(gid)
        actual = None
        if final and {game["team"], game["opponent"]} == {final["away"], final["home"]}:
            if final["away_pts"] is not None and final["home_pts"] is not None:
                actual = final["home_pts"] - final["away_pts"]
                if game["team"] == final["away"]:
                    actual = -actual
        available = watch["forecasts"]
        forecasts = [available[model] for model in MODELS if model in available]
        errors = []
        for row in forecasts:
            row["absolute_error"] = None
            if actual is not None and row["margin"] is not None:
                row["absolute_error"] = round(abs(row["margin"] - actual), 3)
                errors.append(row["absolute_error"])
        closest = []
        if len(errors) >= 2:
            closest = [row["model"] for row in forecasts if row["absolute_error"] == min(errors)]
        output.append(game | {"actual_margin": actual, "forecasts": forecasts, "graded_count": len(errors), "closest": closest})
    return output
