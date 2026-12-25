"""Independent historical walk-forward. No V3 forecast code or parameters imported."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path("work3/openers")
OUT = Path("work4/audit")
DK, ESPN = "DraftKings", "ESPN BET"
KEY = ["season", "muid"]
PAIR = KEY + ["book"]
ROW = PAIR + ["source"]
GRID = [.002, .01, .05, .2, 1., 5.]
CORE = """off3 off2 threes ftr offensive_reb turnovers ft assists defense3 allow3 allow_ft
allow_reb forced steals blocks foul pace points allowed early neutral three_gap match_threes
match_ftr match_offensive_reb match_turnovers tempo_gap tempo tempo_interaction strength_gap
strength efficiency league_total no_vintage pre""".split()
EXTRA = ["box_"+s for s in """off def sos_off sos_def pace def_three def_ftr def_to def_block
def_efg att3 three two free efg orb allow_orb ewm_eff ewm_pace three_variance recent_three
three_volume_sd close_ft foul_rate overtime h2_share_proxy eff_gap interaction pace_gap
environment early neutral""".split()] + """rest busy elo rest_gap elo_gap home_strength conf
tourney campus_km tz known_trip""".split()
RATING = """tempo_gap tempo tempo_interaction strength_gap strength efficiency no_vintage
pace_adjusted_gap simple_gap""".split()
BASE = ROW + """date rowid team1 team2 espn_id total open_total close_total is_close_field
open_over open_under""".split()


def load_data():
    s = pd.read_parquet(ROOT/"base.parquet", columns=BASE)
    s["y"] = s.close_total - s.open_total
    assert s.season.between(2016, 2026).all() and (s.date < "2026-12-24").all()
    assert not s.duplicated(ROW).any() and s.y.notna().all()
    explicit = s.source.eq("explicit")
    assert s.loc[explicit, "is_close_field"].eq(True).all()
    assert s.loc[explicit, ["open_over", "open_under"]].abs().ge(100).all().all()
    # Parquet row numbers are dangerous after a sort. Check the real schedule.
    g = pd.read_parquet("data/processed/games.parquet",
                        columns=KEY + ["date", "team1", "team2", "total"],
                        filters=[("season", ">=", 2016), ("season", "<=", 2026)])
    for col in g:
        assert np.array_equal(g[col].to_numpy()[s.rowid], s[col].to_numpy()), col
    for name, fields in [("x", CORE), ("extra", EXTRA)]:
        a = pd.read_parquet(ROOT/f"{name}.parquet", columns=fields)
        assert len(a) == len(g) and a.index.equals(pd.RangeIndex(len(g)))
        b = a.iloc[s.rowid].reset_index(drop=True)
        if name == "x":
            x = b
        else:
            extra = b
    design = features(x, extra, s.open_total)
    assert design.shape[1] == 80 and np.isfinite(design).all().all()
    return s, design


def features(x, extra, line):
    b = x[CORE[:-1]].copy()
    b["opener"] = line
    b["pace_adjusted_gap"] = line - x.league_total - 2.05*x.tempo - .69*x.efficiency
    b["simple_gap"] = x.pre - line
    return pd.concat([b, extra[EXTRA]], axis=1)


def prep(train, test, weights):
    w = weights/weights.sum()
    mu = w @ train
    sd = np.sqrt(w @ (train - mu)**2 / (1. - w@w))
    sd[sd < 1.e-12] = 1
    return [((v-mu)/sd).clip(-5, 5) for v in (train, test)]


def ridge(train, test, labels, pen, weights=None):
    """Weighted centered normal equations. The intercept is unpenalized."""
    if weights is None:
        weights = np.ones(len(train))
    w = weights / weights.sum()
    a, b = prep(train, test, w)
    mid = w @ a
    a -= mid
    gram = a.T @ (w[:, None]*a)
    target = a.T @ (w*(labels - w@labels))
    return (b-mid) @ np.linalg.solve(gram + np.eye(len(mid))*pen, target) + w@labels


def hierarchy(train, test, labels, pen, book_tr, book_te):
    """Shared slopes plus shrunk book intercept and slope deviations."""
    a, b = prep(train, test, np.ones(len(train)))
    group_train = [a]
    group_test = [b]
    for bk in [DK, ESPN, "mixed"]:
        for grp, design, books in [(group_train, a, book_tr), (group_test, b, book_te)]:
            grp.append((books == bk)[:, None]*np.column_stack([np.ones(len(design)), design])*.5)
    u, v = np.hstack(group_train), np.hstack(group_test)
    mid = u.mean(0)
    u -= mid
    coef = np.linalg.solve(u.T@u + len(u)*pen*np.eye(u.shape[1]), u.T@(labels-labels.mean()))
    return labels.mean() + (v-mid)@coef


def select(s, x):
    """Reconstruct the historical penalty choice on core features only."""
    losses = np.zeros(len(GRID))
    rows = []
    allowed = s.source.isin(["mixed", "explicit"])
    for yr in sorted(s.season[allowed].unique())[1:]:
        past = allowed & (s.season < yr)
        now = allowed & s.season.eq(yr)
        assert s.date[past].max() < s.date[now].min()
        pen = GRID[losses.argmin()] if rows else .2
        rows.append(dict(season=yr, alpha=pen, n=past.sum(), through=s.season[past].max(),
                         **{f"prior_sse_{p}": losses[j] for j, p in enumerate(GRID)}))
        # V3 core grid used uncentered clipped Gram and a corrected intercept.
        a, b = prep(x[past], x[now], np.ones(past.sum()))
        y = s.y[past].to_numpy()
        gram = a.T@a
        vec = a.T@(y-y.mean())
        for j, w in enumerate(GRID):
            beta = np.linalg.solve(gram + len(y)*w*np.eye(a.shape[1]), vec)
            p = y.mean()+(b-a.mean(0))@beta
            losses[j] += ((p-s.y[now].to_numpy())**2).sum()
    return pd.DataFrame(rows).set_index("season")


def forecast(s, design, choices):
    target = s.season.ge(2024)
    preds = pd.DataFrame(index=s.index[target])
    fitlog = []
    x = design.to_numpy(float)
    labels = s.y.to_numpy()
    allowed = s.source.isin(["mixed", "explicit"])
    for yr in (2024, 2025, 2026):
        now = s.season.eq(yr)
        past = allowed & s.season.lt(yr)
        chosen = choices.loc[yr, "alpha"]
        available = sorted(s.season[past].unique())

        def fit(name, mask=past, penalty=.05, cols=None, weight=None, hierarchical=False):
            info = dict(model=name, test_year=yr, alpha=penalty, training=int(mask.sum()),
                        seasons="|".join(map(str, sorted(s.season[mask].unique()))),
                        games=int(s.rowid[mask].nunique()), mixed=int((mask & s.book.eq("mixed")).sum()),
                        dk=int((mask & s.book.eq(DK)).sum()), espn=int((mask & s.book.eq(ESPN)).sum()))
            fitlog.append(info)
            if not mask.any():
                preds.loc[now[target], name] = np.nan
                return
            assert s.date[mask].max() < s.date[now].min() and (past | ~mask).all()
            a, b = x[mask], x[now]
            if cols is not None:
                keep = design.columns.isin(cols)
                a, b = a[:, keep], b[:, keep]
            if hierarchical:
                pred = hierarchy(a, b, labels[mask], penalty,
                                 s.book[mask].to_numpy(), s.book[now].to_numpy())
            else:
                pred = ridge(a, b, labels[mask], penalty, weight)
            preds.loc[s.index[now], name] = pred

        fit("refit", penalty=chosen)
        fit("warmup_only", s.source.eq("mixed") & past, .01)  # 2024 model held fixed
        fit("all_available")
        fit("dk_only", past & s.book.eq(DK))
        fit("espn_only", past & s.book.eq(ESPN))
        fit("explicit_pooled", past & s.source.eq("explicit"))
        fit("warmup_dk", past & s.book.isin(["mixed", DK]))
        fit("warmup_espn", past & s.book.isin(["mixed", ESPN]))
        fit("warmup_fixed05", past & s.source.eq("mixed"))
        for count in (2, 3):
            fit(f"rolling{count}", past & s.season.isin(available[-count:]))
        fit("recency", weight=2.**((s.season[past].to_numpy()-yr)/2.))
        fit("hierarchy", hierarchical=True)
        weight = 1/s.rowid[past].groupby(s.rowid[past]).transform("size").to_numpy()
        fit("one_per_game", weight=weight)
        fit("no_ratings", penalty=chosen, cols=design.columns.difference(RATING))
        fit("only_opener", penalty=chosen, cols=["opener"])
        fit("ratings_opener", penalty=chosen, cols=RATING + ["opener", "league_total"])
        # Prior-only label placebo destroys within-source match while preserving source/year mix.
        rng = np.random.default_rng(406)
        shuffled = s.y[past].groupby([s.season[past], s.book[past]]).transform(
            lambda v: rng.permutation(v.to_numpy())).to_numpy()
        preds.loc[s.index[now], "placebo"] = ridge(x[past], x[now], shuffled, chosen)
    d = pd.concat([s.loc[target], preds], axis=1)
    d["neutral"] = design.loc[target, "neutral"]
    d["strength_gap"] = design.loc[target, "strength_gap"]
    d["missing"] = design.loc[target, "no_vintage"]
    d["early"] = design.loc[target, "early"]
    d["conf"] = design.loc[target, "conf"]
    return d, pd.DataFrame(fitlog)


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    s, design = load_data()
    choices = select(s, design.iloc[:, :37].to_numpy(float))
    d, fitlog = forecast(s, design, choices)
    ref = pd.read_parquet(ROOT/"families.parquet", columns=ROW+["expanded"])
    check = d.merge(ref, on=ROW, validate="1:1")
    assert len(check) == len(d) == len(ref)
    check["delta"] = abs(check.refit-check.expanded)
    print("largest absolute refit difference", check.delta.max(), flush=True)
    assert check.delta.max() < 1.e-9
    check.groupby(["season", "book", "source"]).delta.agg(["size", "max", "mean"]).to_csv(OUT/"replication.csv")
    d.to_parquet(OUT/"historical.parquet", index=False)
    choices.to_csv(OUT/"penalties.csv")
    fitlog.to_csv(OUT/"fits.csv", index=False)


if __name__ == "__main__":
    run()
