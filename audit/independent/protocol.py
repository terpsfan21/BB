"""Section 14: sample sizes, clustering and sequential boundaries for the prospective protocol.  Uses history for the
correlation of bets, and the live record only for typical prices."""
import numpy as np
import pandas as pd
from scipy import stats

import historical as H
from ia_common import CACHE, PRIV, SEED, save

h = pd.read_parquet(CACHE / "hist_B.parquet")
q = h[h.signal.abs() >= 1].copy()
q["backed"] = np.where(q.side > 0, q.team2, q.team1) + q.season.astype(str)
q["faced"] = np.where(q.side > 0, q.team1, q.team2) + q.season.astype(str)
p = q.profit.to_numpy() - q.profit.mean()
iid = (p ** 2).sum()
cl = lambda k: (pd.Series(p).groupby(np.asarray(k)).sum() ** 2).sum()
import glob, json  # noqa: E401,E402
conf = {}
for f in glob.glob(str(H.RAW / "cbbd/lines/20*.json")):
    for x in json.load(open(f)):
        conf[(x["season"], x["homeTeam"])] = x.get("homeConference")
_, names, _ = H.match_cbbd(H.cbbd())
c2 = {(s, names[n]): c for (s, n), c in conf.items() if n in names}
cf = [c2.get((s, a)) or "?" for s, a in zip(q.season, np.where(q.side > 0, q.team2, q.team1))]
deff = {"game date": cl(q.date) / iid, "backed team-season": cl(q.backed) / iid, "opposed team-season": cl(q.faced) / iid, "conference of backed team x season": cl([f"{a}{b}" for a, b in zip(cf, q.season)]) / iid,
        "date and backed team, two-way": (cl(q.date) + cl(q.backed) - iid) / iid}
worst = max(1.0, *deff.values())

live = {m: pd.read_csv(PRIV / f"bets_{m}.csv") for m in ("spread_v1", "totals_v1")}
be, sizes = {}, {}
for m, d in live.items():
    x = d[(d.record == "original") & d.entry_price.notna()]
    pay = np.where(x.entry_price > 0, x.entry_price / 100, 100 / x.entry_price.abs())
    be[m] = {"average_payout": pay.mean(), "break_even_pct": 100 * (1 / (1 + pay)).mean()}
    rows = []
    for w in (53, 53.6, 54, 55, 56, 57):
        r = w / 100 * (1 + pay.mean()) - 1
        sd = np.sqrt(w / 100 * (1 - w / 100)) * (1 + pay.mean())
        if r <= 0:
            continue
        n = {pw: int(np.ceil(((stats.norm.ppf(.975) + stats.norm.ppf(pw)) * sd / r) ** 2 * worst)) for pw in (.8, .9)}
        rows.append({"true_win_pct": w, "true_roi_pct": 100 * r, "bets_80_power": n[.8], "bets_90_power": n[.9]})
    sizes[m] = rows
c = pd.read_csv(PRIV / "clv_bets.csv")
ev = {}
for m, src in (("spread_v1", "Pinnacle"), ("totals_v1", "DraftKings close (ESPN record)")):
    x = c[(c.model == m) & (c.record == "original") & (c.closing_source == src)].ev_vs_close_pct
    ev[m] = {"sd_pct": x.std(), "bets_to_detect_1pct": int(np.ceil(((1.96 + .8416) * x.std() / 1) ** 2 * worst)), "bets_to_detect_2pct": int(np.ceil(((1.96 + .8416) * x.std() / 2) ** 2 * worst))}

# sequential boundaries: O'Brien-Fleming-type spending (Lan-DeMets), one-sided 2.5% for each model (5% across the two)
N = 6000
looks = np.array([250, 500, 1000, 2000, N])
tf = looks / N
A = .025
spend = 2 * (1 - stats.norm.cdf(stats.norm.ppf(1 - A / 2) / np.sqrt(tf)))
rng = np.random.default_rng(SEED)
M = 4_000_000
B = np.zeros(M, dtype=np.float32)
alive = np.ones(M, bool)
prev, used, z = 0.0, 0.0, []
for t, s in zip(tf, spend):
    B += rng.standard_normal(M, dtype=np.float32) * np.float32(np.sqrt(t - prev))
    prev = t
    Z = B / np.sqrt(t)
    need = (s - used) * M
    v = np.sort(Z[alive])[::-1]
    b = float(v[int(need)]) if need >= 20 else float(stats.norm.isf(max(s - used, 1e-15)))
    z.append(b)
    hit = alive & (Z >= b)
    used += hit.mean()
    alive &= ~hit
pay = be["spread_v1"]["average_payout"]
sd = np.sqrt(.5 * .5) * (1 + pay)
rows = [{"bets": int(n), "information": float(f), "z_needed": b, "one_sided_p_needed": float(stats.norm.sf(b)), "roi_needed_pct": 100 * b * sd * np.sqrt(worst) / np.sqrt(n)} for n, f, b in zip(looks, tf, z)]
out = {"design_effects": deff, "design_effect_used": worst, "live_prices": be, "sample_sizes": sizes, "clv_sample_sizes": ev, "formal_n": N, "alpha_per_model_one_sided": A, "boundaries": rows,
       "bets_per_season": {"spread_backtest_median": float(q.groupby("season").size().median())}}
save("protocol", out)
if __name__ == "__main__":
    for k, v in out.items():
        print(k, v if not isinstance(v, dict) else {a: b for a, b in v.items()})
