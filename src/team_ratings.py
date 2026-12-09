"""Independent team ratings and walk-forward forecasts. Uses only completed game results."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.linalg import spsolve

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "data/processed/games.parquet"
MODEL = "team_ratings_v2"
PRIOR_MODEL = "team_ratings_returning_minutes_v2"
RETURNING_COLUMNS = ["t1_ret_min", "t2_ret_min"]
GAME_COLUMNS = ["season", "muid", "date", "team1", "team2", "neutral", "t1_pts", "t2_pts", "poss", "poss_40"]
BENCHMARK_COLUMNS = ["pre_t1_pts", "pre_t2_pts", "pre_total", "close_total", "close_source"]
TEAM_PENALTY = 8.0
VENUE_PENALTY = 8.0
# v2: the home edge is anchored to the previous season's end-of-season value.  Left free, it soaks up
# the early-season habit of strong teams hosting weak ones and runs at twice its settled size in November.
VENUE_PRIOR_PENALTY = 3000.0
DEFAULT_VENUE = 1.5
# v2: with no dated roster file, each team starts at this share of its previous season-end effects.
CARRYOVER = 0.5
BASELINE_PENALTY = 12.0
DEFAULT_BASELINES = (102.0, 67.0)


def completed(games):
    """Return eligible games, rejecting ambiguous game identities."""
    games = games.dropna(subset=GAME_COLUMNS)
    games = games[games.neutral.isin([0, 1]) & games.poss.gt(0) & games.poss_40.gt(0)].copy()
    games["date"] = pd.to_datetime(games.date).dt.normalize()
    if games.duplicated(["season", "muid"]).any():
        raise ValueError("Duplicate game IDs within a season")
    return games.sort_values(["date", "muid"]).reset_index(drop=True)


def baselines(games):
    if games.empty:
        return DEFAULT_BASELINES
    efficiency = 100 * (games.t1_pts + games.t2_pts).sum() / (2 * games.poss.sum())
    return float(efficiency), float(games.poss_40.mean())


def design(columns, values, width):
    rows = np.repeat(np.arange(len(columns)), columns.shape[1])
    return sparse.csr_matrix((values.ravel(), (rows, columns.ravel())), shape=(len(columns), width))


def ridge_fit(x, y, penalty, center):
    lhs = (x.T @ x).tocsc() + sparse.diags(penalty, format="csc")
    rhs = np.asarray(x.T @ y).ravel()
    if center.ndim == 2:
        return spsolve(lhs, rhs[:, None] + penalty[:, None] * center)
    return spsolve(lhs, rhs + penalty * center)


class RatingSeason:
    """Reuse one season's design matrices; only earlier dates enter each fit."""

    def __init__(self, games, prior, venue_prior=None):
        self.games = games
        self.prior = prior
        self.venue_prior = venue_prior
        self.teams = pd.Index(sorted(set(games.team1) | set(games.team2)))
        n = len(self.teams)
        a, h = self.teams.get_indexer(games.team1), self.teams.get_indexer(games.team2)
        z = np.zeros(len(games), dtype=int)
        ones = np.ones(len(games))
        self.venue = 1 - games.neutral.to_numpy(dtype=float)
        self.away, self.home = a, h
        # The efficiency rows alternate away offense and home offense for each game.
        offense = np.column_stack([a, h]).ravel()
        opponent = np.column_stack([h, a]).ravel()
        side = np.column_stack([-self.venue, self.venue]).ravel()
        cols = np.column_stack([z.repeat(2), offense + 1, opponent + n + 1, z.repeat(2) + 2 * n + 1])
        vals = np.column_stack([ones.repeat(2), ones.repeat(2), ones.repeat(2), side])
        self.eff_x = design(cols, vals, 2 * n + 2)
        self.eff_y = (100 * games[["t1_pts", "t2_pts"]].to_numpy() / games.poss.to_numpy()[:, None]).ravel()
        self.pace_x = design(np.column_stack([z, a + 1, h + 1]), np.ones((len(games), 3)), n + 1)
        self.pace_y = games.poss_40.to_numpy(dtype=float)
        self.eff_penalty = np.r_[BASELINE_PENALTY, np.full(2 * n, TEAM_PENALTY),
                                 VENUE_PENALTY if venue_prior is None else VENUE_PRIOR_PENALTY]
        self.pace_penalty = np.r_[BASELINE_PENALTY, np.full(n, TEAM_PENALTY)]

    def efficiency_center(self, previous=None, retention=None):
        n = len(self.teams)
        center = np.zeros(2 * n + 2)
        center[0] = self.prior[0]
        if self.venue_prior is not None:
            center[-1] = self.venue_prior
        if previous is not None and retention is not None:
            effects = previous.reindex(self.teams).fillna(0)
            shares = retention.reindex(self.teams).fillna(0).to_numpy()
            center[1:n + 1] = effects.offense.to_numpy() * shares
            center[n + 1:2 * n + 1] = effects.defense.to_numpy() * shares
        return center

    def fit(self, before, center=None):
        if center is None:
            center = self.efficiency_center()
        eff = ridge_fit(self.eff_x[:2 * before], self.eff_y[:2 * before], self.eff_penalty, center)
        pace_center = np.r_[self.prior[1], np.zeros(len(self.teams))]
        pace = ridge_fit(self.pace_x[:before], self.pace_y[:before], self.pace_penalty, pace_center)
        return eff, pace

    def settled_venue_effect(self):
        """End-of-season home edge from the unanchored fit: next season's anchor."""
        free = RatingSeason(self.games, self.prior)
        return float(free.fit(len(self.games))[0][-1])

    def final_efficiency_effects(self):
        n = len(self.teams)
        eff, _ = self.fit(len(self.games))
        return pd.DataFrame({"offense": eff[1:n + 1], "defense": eff[n + 1:2 * n + 1]}, index=self.teams)

    def forecast(self, start, end, eff, pace):
        possessions = self.pace_x[start:end] @ pace
        values = self.eff_x[2 * start:2 * end] @ eff
        if eff.ndim == 2:
            points = values.reshape(end - start, 2, -1) * possessions[:, None, None] / 100
        else:
            points = values.reshape(-1, 2) * possessions[:, None] / 100
        return points[:, 0], points[:, 1], possessions

    def ratings(self, before, eff, pace):
        n = len(self.teams)
        counts = np.bincount(np.r_[self.away[:before], self.home[:before]], minlength=n)
        ratings = pd.DataFrame({
            "team": self.teams, "games": counts, "adj_o": eff[0] + eff[1:n + 1],
            "adj_d": eff[0] + eff[n + 1:2 * n + 1], "tempo": pace[0] + pace[1:],
        })
        ratings["rating"] = ratings.adj_o - ratings.adj_d
        ratings = ratings[ratings.games.gt(0)].sort_values(["rating", "team"], ascending=[False, True])
        return ratings.assign(rank=np.arange(1, len(ratings) + 1))


def archived_retention(games):
    parts = [games[[team, share]].set_axis(["team", "share"], axis=1)
             for team, share in zip(("team1", "team2"), RETURNING_COLUMNS)]
    roster = pd.concat(parts).dropna().drop_duplicates()
    if roster.team.duplicated().any() or not roster.share.between(0, 1).all():
        raise ValueError("Expected one returning-minutes fraction per team and season")
    return roster.set_index("team").share


def walk_forward(history, compare_priors=False):
    forecasts = []
    previous = None
    prior = DEFAULT_BASELINES
    venue = DEFAULT_VENUE
    for _, games in history.groupby("season", sort=True):
        season = RatingSeason(games.reset_index(drop=True), prior, venue)
        center = season.efficiency_center()
        if previous is not None and not compare_priors:
            center = season.efficiency_center(previous, pd.Series(CARRYOVER, index=season.teams))
        if compare_priors:
            shares = archived_retention(games)
            fixed = pd.Series(0.5, index=shares.index)
            center = np.column_stack([center, season.efficiency_center(previous, fixed),
                                      season.efficiency_center(previous, shares)])
        for day, positions in season.games.groupby("date", sort=True).indices.items():
            start, end = positions[0], positions[-1] + 1
            eff, pace = season.fit(start, center)
            away, home, tempo = season.forecast(start, end, eff, pace)
            rows = season.games.iloc[start:end].copy()
            rows["fit_before"], rows["model_tempo"] = day, tempo
            if compare_priors:
                for i, tag in enumerate(("model", "fixed", "returning")):
                    rows[f"{tag}_away"], rows[f"{tag}_home"] = away[:, i], home[:, i]
            else:
                rows["model_away"], rows["model_home"] = away, home
            forecasts.append(rows)
        previous = season.final_efficiency_effects()
        venue = season.settled_venue_effect()
        prior = baselines(games)
    return pd.concat(forecasts, ignore_index=True)


def opening_day_retention(path, season_year, first_game):
    """Read a dated preseason CSV whose fractions were archived before opening day."""
    data = pd.read_csv(path, dtype={"team": str})
    dates = pd.to_datetime(data.snapshot_date, format="%Y-%m-%d", errors="raise")
    good = (not data.empty and data.team.notna().all() and data.team.is_unique
            and data.season.eq(season_year).all() and data.returning_minutes.between(0, 1).all()
            and dates.notna().all() and dates.max() < first_game)
    if not good:
        raise ValueError("Use unique teams, fractions in [0, 1], and dated rows from before opening day")
    return data.set_index("team").returning_minutes, dates.max().date().isoformat()


def make_snapshot(games, past, season_year, as_of, returning_minutes_path=None):
    cutoff = pd.Timestamp(as_of).normalize()
    games = completed(games)
    games = games[(games.season == season_year) & (games.date < cutoff)]
    if games.empty:
        return None
    previous = past[(past.season == season_year - 1) & (past.date < cutoff)]
    before_previous = past[(past.season == season_year - 2) & (past.date < cutoff)]
    venue = DEFAULT_VENUE
    if not previous.empty:
        venue = RatingSeason(previous.reset_index(drop=True), baselines(before_previous)).settled_venue_effect()
    season = RatingSeason(games, baselines(previous), venue)
    center = None
    snapshot_date = None
    if returning_minutes_path is not None:
        if previous.empty:
            raise ValueError("The returning-minutes prior requires last season's completed games")
        shares, snapshot_date = opening_day_retention(returning_minutes_path, season_year, games.date.min())
        before_previous = past[(past.season == season_year - 2) & (past.date < previous.date.min())]
        last = RatingSeason(previous, baselines(before_previous)).final_efficiency_effects()
        center = season.efficiency_center(last, shares)
    elif not previous.empty:
        last = RatingSeason(previous.reset_index(drop=True), baselines(before_previous)).final_efficiency_effects()
        center = season.efficiency_center(last, pd.Series(CARRYOVER, index=season.teams))
    eff, pace = season.fit(len(games), center)
    rating = season.ratings(len(games), eff, pace).round(4)
    return {
        "model": PRIOR_MODEL if snapshot_date else MODEL, "season": int(season_year),
        "date": cutoff.date().isoformat(), "trained_through": games.date.max().date().isoformat(),
        "returning_minutes_as_of": snapshot_date, "teams": rating.to_dict(orient="records"),
        # The three constants a matchup projection needs on top of the team rows.
        "baseline_efficiency": round(float(eff[0]), 4), "baseline_tempo": round(float(pace[0]), 4),
        "home_edge": round(float(eff[-1]), 4), "home_edge_anchor": round(venue, 4),
        "carryover": None if snapshot_date or previous.empty else CARRYOVER,
    }


def project_game(snapshot, away, home, neutral=False):
    """Projected regulation score from a snapshot, or None when either team is unrated.
    Matches RatingSeason.forecast: the spread is the home team's number (negative = home favoured)."""
    rows = {row["team"]: row for row in snapshot["teams"]}
    if away not in rows or home not in rows:
        return None
    a, h = rows[away], rows[home]
    base, edge = snapshot["baseline_efficiency"], 0.0 if neutral else snapshot["home_edge"]
    possessions = a["tempo"] + h["tempo"] - snapshot["baseline_tempo"]
    away_pts = (a["adj_o"] + h["adj_d"] - base - edge) * possessions / 100
    home_pts = (h["adj_o"] + a["adj_d"] - base + edge) * possessions / 100
    return {"away": round(away_pts, 1), "home": round(home_pts, 1), "total": round(away_pts + home_pts, 1),
            "spread": round(away_pts - home_pts, 1), "tempo": round(possessions, 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, required=True, help="Season ending year")
    parser.add_argument("--as-of", required=True, help="First excluded date (YYYY-MM-DD)")
    parser.add_argument("--output", type=Path, default=ROOT / "data/raw/team_ratings")
    parser.add_argument("--returning-minutes", type=Path, help="Optional dated preseason CSV")
    args = parser.parse_args()
    history = completed(pd.read_parquet(HISTORY, columns=GAME_COLUMNS))
    games = history
    if args.season > history.season.max():
        from build_dataset import load_sked

        games = load_sked(args.season)
        games = games[games.game_type != "non_d1"]
    snapshot = make_snapshot(games, history, args.season, args.as_of, args.returning_minutes)
    if snapshot is None:
        parser.exit(1, "No completed Division I games before the cutoff.\n")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "ratings.json").write_text(json.dumps(snapshot, indent=2) + "\n")
    pd.DataFrame(snapshot["teams"]).assign(date=snapshot["date"]).to_csv(args.output / "ratings.csv", index=False)
    print(f"{len(snapshot['teams'])} teams rated through {snapshot['trained_through']}")


if __name__ == "__main__":
    main()
