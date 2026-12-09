"""Build the data behind the one-page daily board from the forward log.

Writes data/forward/view/view.json with four tables:
  board      upcoming games with the frozen v1 signal and the totals seen at each book
  scorecard  the running forward-test record of flagged bets
  recent     the latest settled flagged bets
  summary    one row of headline counts

The signal is the frozen v1 market-error signal (expected final total minus the closing total, in
points).  It is not a projected total.  Bet rule (frozen): OVER at +1.5 or more, UNDER at -1.5 or less.

Also logs Bovada totals from the CollegeBasketballData API into data/forward/lines.csv (source
"cbbd"), one or two API requests per run.  Skipped quietly if the API is unreachable.

  python3 src/daily_view.py
"""
import datetime as dt
import json
import os
import sys
import urllib.request

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_dataset as B            # noqa: E402
from phase2 import bets              # noqa: E402

FWD = os.path.join(ROOT, "data", "forward")
VIEW = os.path.join(FWD, "view")
API = "https://api.collegebasketballdata.com"
LINE_COLS = ["obs_ts_utc", "source", "espn_id", "observed", "provider", "total", "over_odds", "under_odds",
             "open_total", "open_over", "open_under", "close_total", "close_over", "close_under", "book_last_update"]
TH = 1.5
MY_BOOKS = {"FanDuel", "BetMGM", "Caesars"}      # the owner's current books; DraftKings is a reference they could add
SHOP = os.path.join(ROOT, "data", "raw", "4codds", "price_shop.csv")   # hand-uploaded 4codds exports; not committed
PL = os.path.join(ROOT, "data", "raw", "propline", "totals.csv")     # PropLine API totals (FanDuel, BetMGM, DraftKings, Pinnacle); not committed
DAYS_AHEAD = 4


def api(path):
    h = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    if os.environ.get("CBBD_API_KEY"):
        h["Authorization"] = "Bearer " + os.environ["CBBD_API_KEY"]
    return json.loads(urllib.request.urlopen(urllib.request.Request(API + path, headers=h), timeout=90).read())


def log_bovada(now, today):
    """Append new or changed Bovada pre-tip totals to lines.csv.  Returns rows added."""
    idp = f"{FWD}/cbbd_game_ids.csv"
    ids = pd.read_csv(idp, dtype=str) if os.path.exists(idp) else pd.DataFrame(columns=["game_id", "espn_id"])
    rng = f"startDateRange={today}&endDateRange={today + dt.timedelta(days=DAYS_AHEAD)}"
    L = api(f"/lines?season={B_SEASON}&{rng}")
    if not set(str(x["gameId"]) for x in L if x.get("lines")) <= set(ids.game_id):
        G = api(f"/games?{rng}")
        ids = pd.concat([ids, pd.DataFrame({"game_id": [str(g["id"]) for g in G], "espn_id": [str(g.get("sourceId") or "") for g in G]})])
        ids = ids.drop_duplicates("game_id", keep="last")
        ids.to_csv(idp, index=False)
    m = dict(zip(ids.game_id, ids.espn_id))
    old = pd.read_csv(f"{FWD}/lines.csv", dtype=str)
    last = old[old.source == "cbbd"].drop_duplicates("espn_id", keep="last").set_index("espn_id").total.astype(float).to_dict()
    rows = []
    for x in L:
        e = m.get(str(x["gameId"]))
        if not e or pd.Timestamp(x["startDate"]) <= pd.Timestamp(now):
            continue
        for l in x.get("lines") or []:
            if l.get("provider") == "Bovada" and l.get("overUnder") is not None and last.get(e) != float(l["overUnder"]):
                rows.append({"obs_ts_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "cbbd", "espn_id": e, "observed": "pre_tip",
                             "provider": "Bovada", "total": l["overUnder"], "open_total": l.get("overUnderOpen")})
    if rows:
        pd.DataFrame(rows).reindex(columns=LINE_COLS).to_csv(f"{FWD}/lines.csv", mode="a", header=False, index=False)
    return len(rows)


def payout(a):
    return a / 100.0 if a > 0 else 100.0 / abs(a)


def american(p):
    """Fair American odds for a win probability."""
    if p is None or not 0 < p < 1:
        return None
    return round(-100 * p / (1 - p)) if p >= 0.5 else round(100 * (1 - p) / p)


def num(v, nd=1):
    return None if v is None or pd.isna(v) else round(float(v), nd)


def main():
    now = dt.datetime.now(dt.timezone.utc)
    today = pd.Timestamp(now).tz_convert("America/New_York").date()
    os.makedirs(VIEW, exist_ok=True)
    try:
        import fetch_propline
        print("propline: %d new or changed totals, %s requests left today" % fetch_propline.fetch())
    except Exception as e:
        print("propline skipped:", str(e)[:120])
    try:
        added = log_bovada(now, today)
    except Exception as e:
        added = f"skipped ({e})"
    p = pd.read_csv(f"{FWD}/predictions.csv", dtype={"espn_id": str})
    p = p[p.kind == "prospective"]
    ln = pd.read_csv(f"{FWD}/lines.csv", dtype={"espn_id": str})
    ln["provider"] = ln.provider.replace({"Draft Kings": "DraftKings"})      # ESPN changed the label mid-season
    for c in ("total", "over_odds", "under_odds", "open_total", "close_total", "open_over", "open_under", "close_over", "close_under"):
        ln[c] = pd.to_numeric(ln[c], errors="coerce")
    pre = ln[(ln.observed == "pre_tip") & ln.total.notna()].sort_values("obs_ts_utc")
    # a line seen after tip-off is an in-play number, not a pre-game one
    tips = p.dropna(subset=["tip_utc"]).drop_duplicates("espn_id", keep="last").set_index("espn_id").tip_utc
    pre = pre[pre.obs_ts_utc < pre.espn_id.map(tips).fillna("9999")]
    src = pd.read_csv(f"{FWD}/ratings_sources.csv") if os.path.exists(f"{FWD}/ratings_sources.csv") else pd.DataFrame(columns=["ratings_snapshot", "source"])
    saved = set(src[src.source.astype(str).str.startswith("current_copy")].ratings_snapshot)

    # ------------------------------------------------------------------ board
    # Fair total and win chance.  The signal estimates (final - market total); past seasons show the
    # final lands about beta * signal from the close, with a spread of sd points (calibration.json,
    # fitted on walk-forward signals from earlier seasons; no 2026-27 result is used).
    cal = json.load(open(f"{VIEW}/calibration.json"))
    beta, sd = cal["beta_close"], cal["resid_sd_close"]
    from statistics import NormalDist
    b = p.sort_values("run_ts_utc").drop_duplicates("muid", keep="last")
    b = b[(b.game_date >= str(today)) & (b.game_date <= str(today + dt.timedelta(days=DAYS_AHEAD)))].copy()
    first = lambda prov: pre[pre.provider == prov].drop_duplicates("espn_id", keep="first").set_index("espn_id")   # noqa: E731
    latest = lambda prov: pre[pre.provider == prov].drop_duplicates("espn_id", keep="last").set_index("espn_id")   # noqa: E731
    dk0, dk1, ka, bo = first("DraftKings"), latest("DraftKings"), latest("Kalshi"), latest("Bovada")
    shop = pd.read_csv(SHOP, dtype={"espn_id": str}).sort_values("obs_ts_utc") if os.path.exists(SHOP) else pd.DataFrame(columns=["muid"])
    pl = pd.read_csv(PL, dtype={"espn_id": str}).sort_values("obs_ts_utc") if os.path.exists(PL) else pd.DataFrame(columns=["muid", "obs_ts_utc"])
    plp = os.path.join(os.path.dirname(PL), "last_poll.txt")
    pl_poll = open(plp).read().strip() if os.path.exists(plp) else None
    polls = pd.read_csv(f"{FWD}/polls.csv", dtype=str)
    last_poll = polls[polls.source == "espn"].obs_ts_utc.max()
    rows = []
    for r in b.itertuples():
        e, s = r.espn_id, float(r.signal)
        side = 1 if s >= TH else (-1 if s <= -TH else 0)
        tip = pd.Timestamp(r.tip_utc) if isinstance(r.tip_utc, str) else None
        books = {"DraftKings": dk1.total.get(e), "Bovada": bo.total.get(e), "Kalshi": ka.total.get(e)}
        books = {k: float(v) for k, v in books.items() if v is not None and not pd.isna(v)}
        # hand-uploaded 4codds rows for this game, seen before tip-off
        sh = shop[(shop.muid == r.muid) & (shop.obs_ts_utc < (r.tip_utc if isinstance(r.tip_utc, str) else "9999"))] if len(shop) else shop
        # latest PropLine total per book for this game, seen before tip-off
        pg = pl[(pl.muid == r.muid) & (pl.obs_ts_utc < (r.tip_utc if isinstance(r.tip_utc, str) else "9999"))].drop_duplicates("book", keep="last") if len(pl) else pl
        pgd = {x.book: x for x in pg.itertuples()}
        books.update({k: float(v.total) for k, v in pgd.items() if k != "DraftKings"})    # DraftKings is already there from the ESPN log
        totals = list(books.values()) + ([float(sh.total.iloc[-1])] if len(sh) else [])
        anchor = float(np.median(totals)) if totals else None        # the market total: middle of the current numbers
        fair = anchor + beta * s if anchor is not None else None
        # the spread of finals around the line grows with the total, so a point is worth more on a low total
        sd_g = cal["sd_intercept"] + cal["sd_per_point_of_total"] * anchor if anchor is not None else sd
        d0, d1 = dk0.total.get(e), dk1.total.get(e)
        # the best line at the owner's books, from 4codds rows whose best price is at one of them;
        # if none is on file, fall back to DraftKings (no account yet) so the row still shows a price, labelled as such
        cands, ref = [], []
        if side:
            dkp = (dk1.over_odds.get(e) if side == 1 else dk1.under_odds.get(e)) if e in dk1.index else None
            if d1 is not None and not pd.isna(d1) and dkp is not None and not pd.isna(dkp):
                ref.append((float(d1), float(dkp), "DraftKings (no account)", last_poll))    # unchanged lines are not re-logged, so use the last poll
            for x in sh.itertuples():
                bk, pr = (x.over_book, x.over_price) if side == 1 else (x.under_book, x.under_price)
                if bk in MY_BOOKS and not pd.isna(pr):
                    cands.append((float(x.total), float(pr), bk, x.obs_ts_utc))
            for bk, x in pgd.items():
                pr = x.over_price if side == 1 else x.under_price
                if bk in MY_BOOKS and not pd.isna(pr):
                    cands.append((float(x.total), float(pr), bk, pl_poll or x.obs_ts_utc))    # unchanged lines are not re-logged, so use the last poll
            cands = cands or ref
        my = None
        for tot, pr, bk, seen in cands:
            pw = NormalDist().cdf((fair - tot) * side / sd_g)
            ev = pw * payout(pr) - (1 - pw)
            if my is None or ev >= my["ev"]:      # on a tie the later (fresher) source wins
                my = {"total": tot, "price": pr, "book": bk, "seen": seen, "p": pw, "ev": ev}
        pwin = my["p"] if my else None
        tip_et = tip.tz_convert("America/New_York") if tip is not None else None
        rows.append({
            "game": f"{r.team1_away} at {r.team2_home}" if not r.neutral else f"{r.team1_away} vs {r.team2_home}",
            "muid": r.muid, "date": r.game_date,
            "tip": tip_et.strftime("%a %b %-d, %-I:%M %p") if tip_et is not None else r.game_date,
            "tip_utc": r.tip_utc if isinstance(r.tip_utc, str) else None,
            "away": r.team1_away, "home": r.team2_home, "neutral": int(r.neutral),
            "signal": round(s, 2), "abs_signal": round(abs(s), 2),
            "play": "Over" if side == 1 else ("Under" if side == -1 else ""),
            "tier": "bet" if side else "",
            "fair_total": num(fair), "win_pct": num(100 * pwin if pwin is not None else None), "fair_odds": american(pwin),
            "status": "started" if (tip is not None and tip <= pd.Timestamp(now)) else "upcoming",
            "dk_first": num(d0), "dk_now": num(d1),
            "dk_move": num(d1 - d0) if d0 is not None and d1 is not None and not pd.isna(d0) and not pd.isna(d1) else None,
            "bovada_open": num(bo.open_total.get(e)), "bovada_now": num(bo.total.get(e)), "kalshi_now": num(ka.total.get(e)),
            "fanduel_now": num(books.get("FanDuel")), "betmgm_now": num(books.get("BetMGM")), "pinnacle_now": num(books.get("Pinnacle")),
            "market_total": num(anchor, 2),
            "my_total": num(my["total"]) if my else None, "my_price": num(my["price"], 0) if my else None, "my_book": my["book"] if my else None,
            "my_seen": pd.Timestamp(my["seen"]).tz_convert("America/New_York").strftime("%-I:%M %p") if my else None,
            "ev_pct": num(100 * my["ev"]) if my else None,
            "ratings": "saved copy" if r.ratings_snapshot in saved else "Torvik snapshot",
            "signal_logged_utc": r.run_ts_utc,
        })
    board = sorted(rows, key=lambda x: (x["date"], x["tier"] == "", -x["abs_signal"]))

    # ------------------------------------------------------------------ scorecard
    res = B.load_sked(B_SEASON)[["muid", "t1_pts", "t2_pts", "overtimes"]]
    res["final"] = res.t1_pts + res.t2_pts
    d = p.sort_values("run_ts_utc").drop_duplicates("muid", keep="first")          # the earliest signal is the one scored
    d = d.merge(res, on="muid", how="inner")
    post = ln[(ln.observed == "post_game") & (ln.provider == "DraftKings")].drop_duplicates("espn_id", keep="last")
    d = d.merge(post[["espn_id", "open_total", "open_over", "open_under", "close_total", "close_over", "close_under"]], on="espn_id", how="left")
    fl = pre[pre.provider == "DraftKings"].merge(d[["espn_id", "run_ts_utc"]], on="espn_id")
    fl = fl[fl.obs_ts_utc >= fl.run_ts_utc].drop_duplicates("espn_id", keep="first")
    d = d.merge(fl[["espn_id", "total", "over_odds", "under_odds"]].rename(columns={"total": "seen_total", "over_odds": "seen_over", "under_odds": "seen_under"}),
                on="espn_id", how="left")
    d["side"] = np.where(d.signal >= TH, 1, np.where(d.signal <= -TH, -1, 0))
    d["ratings"] = np.where(d.ratings_snapshot.isin(saved), "saved copy", "Torvik snapshot")
    sc = []
    for grp, dd in (("All signals", d), ("Torvik snapshot", d[d.ratings == "Torvik snapshot"]), ("Saved copy", d[d.ratings == "saved copy"])):
        for nm, line, oo, uo in (("DraftKings open", "open_total", "open_over", "open_under"),
                                 ("DraftKings close", "close_total", "close_over", "close_under"),
                                 ("First DraftKings line seen after the signal", "seen_total", "seen_over", "seen_under")):
            x = bets(dd.signal, dd.final, dd[line], TH, dd[oo], dd[uo]) if len(dd) else {"bets": 0}
            if grp != "All signals" and not x.get("bets"):
                continue
            w = int(round(x["win%"] * x["bets"] / 100)) if x.get("bets") else 0
            sc.append({"ratings": grp, "line": nm, "key": f"{grp}|{nm}", "bets": x.get("bets", 0), "wins": w, "losses": x.get("bets", 0) - w,
                       "win_pct": num(x.get("win%")), "ci_lo": num(x.get("ci_lo")), "ci_hi": num(x.get("ci_hi")),
                       "roi_pct": num(x.get("ROI%")), "roi_lo": num(x.get("ROI_lo")), "roi_hi": num(x.get("ROI_hi"))})
    f = d[(d.side != 0) & d.open_total.notna() & d.close_total.notna()].copy()
    f["clv"] = (f.close_total - f.open_total) * f.side
    summ = {"settled_games": int(len(d)), "settled_with_dk_close": int(d.close_total.notna().sum()), "flagged_with_open_and_close": int(len(f)),
            "clv_mean": num(f.clv.mean(), 2), "clv_toward_pct": num(100 * (f.clv > 0).mean()), "clv_against_pct": num(100 * (f.clv < 0).mean()),
            "open_win_pct": next((r["win_pct"] for r in sc if r["key"] == "All signals|DraftKings open"), None),
            "open_bets": next((r["bets"] for r in sc if r["key"] == "All signals|DraftKings open"), 0),
            "upcoming_flagged": sum(1 for r in board if r["tier"] and r["status"] == "upcoming"),
            "upcoming_games": sum(1 for r in board if r["status"] == "upcoming"),
            "built_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_odds_poll_utc": str(ln[ln.source != "cbbd"].obs_ts_utc.max())}

    # ------------------------------------------------------------------ recent settled flagged bets
    f = f.sort_values(["game_date", "muid"], ascending=False).head(30)
    rec = []
    for r in f.itertuples():
        o = np.sign((r.final - r.open_total) * r.side)
        c = np.sign((r.final - r.close_total) * r.side)
        rec.append({"muid": r.muid, "date": r.game_date, "game": f"{r.team1_away} at {r.team2_home}", "play": "Over" if r.side == 1 else "Under",
                    "signal": round(float(r.signal), 2), "open": num(r.open_total), "close": num(r.close_total), "final": int(r.final),
                    "result_open": {1: "Win", -1: "Loss", 0: "Push"}[int(o)], "result_close": {1: "Win", -1: "Loss", 0: "Push"}[int(c)],
                    "clv": num(r.clv), "ot": int(r.overtimes > 0)})

    code = open(os.path.abspath(__file__)).read()
    meta = [{"label": "daily_view.py", "value": code, "type": "code", "lang": "python"},
            {"label": "Fair-total calibration", "value": json.dumps(cal)},
            {"label": "Inputs", "value": "data/forward/predictions.csv, lines.csv, ratings_sources.csv; Torvik results file"}]
    json.dump({"board": board, "scorecard": sc, "recent": rec, "summary": [summ], "meta": meta},
              open(f"{VIEW}/view.json", "w"), allow_nan=False)
    print(f"daily view {summ['built_utc']}: board {len(board)} games ({summ['upcoming_flagged']} flagged upcoming), "
          f"scorecard open {summ['open_bets']} bets {summ['open_win_pct']}%, CLV {summ['clv_mean']}, Bovada rows added: {added}")


B_SEASON = 2027

if __name__ == "__main__":
    main()
