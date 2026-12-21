"""Sportsbook quote validation for spreads and totals.

Every quote keeps its original values and gets one status:

  VALID        usable as an executable price, as far as the archive can show
  QUARANTINED  something is off but not proven wrong; not used until resolved
  INVALID      shown to be wrong, or not a pregame price

A quote that merely differs from other books stays VALID and is flagged MARKET_OUTLIER: a real outlier can be real
value.  Reasons and flags are lists joined with "|"; reasons explain a status, flags are information only.

Two passes, kept apart on purpose:
  live          uses only what was known when the quote was seen (plus the pregame projection, when supplied)
  retrospective may also use later quotes, and is the pass used for grading
"""
import difflib
from pathlib import Path

import numpy as np
import pandas as pd

RULES_VERSION = "quotes-1"
VALID, QUARANTINED, INVALID = "VALID", "QUARANTINED", "INVALID"
MARKETS = ("spread", "total")

MIN_FLIP = 3.0            # a reversal is only meaningful when the line is at least this far from a pick'em
FLIP_MATCH = 2.0          # after changing the sign, the quote must be this close to the reference
CORRECTION_HOURS = 6      # how far ahead the retrospective pass looks for the same book's corrected number
CONSENSUS_MINUTES = 30
OUTLIER = {"spread": 2.0, "total": 3.0}        # flag only
EXTREME = {"spread": 8.0, "total": 10.0}       # quarantine
JUMP = {"spread": 4.0, "total": 6.0}           # flag only
WRONG_PERIOD = 0.70       # a "total" below this share of the other books' total is another market (e.g. first half)
STALE_FLAG_MIN, STALE_QUARANTINE_MIN = 30, 60
HOLD_RANGE = (0.0, 0.12)
POINT_RANGE = {"spread": (-60, 60), "total": (90, 220)}

# Feed spelling -> schedule spelling.  Exact names only: anything not equal after normalising and not listed here is
# never matched by similarity alone.
ALIASES = {
    "uconn": "Connecticut", "uic": "Illinois Chicago", "fau": "Florida Atlantic", "ul monroe": "Louisiana Monroe",
    "ole miss": "Mississippi", "ualbany": "Albany", "long island university": "LIU", "se louisiana": "Southeastern Louisiana",
    "utrgv": "UT Rio Grande Valley", "queens university": "Queens", "sam houston": "Sam Houston St.", "omaha": "Nebraska Omaha",
    "south carolina upstate": "USC Upstate", "ut martin": "Tennessee Martin", "iu indianapolis": "IU Indy",
    "american university": "American", "app state": "Appalachian St.", "lsu new orleans": "New Orleans",
    "loyola maryland": "Loyola MD", "charlotte 49ers": "Charlotte", "nicholls": "Nicholls St.", "grambling": "Grambling St.",
    "california baptist": "Cal Baptist", "kansas city": "UMKC", "texas am": "Texas A&M", "siu edwardsville": "SIU Edwardsville",
    "mcneese": "McNeese St.", "seattle u": "Seattle", "texas a m corpus christi": "Texas A&M Corpus Chris",
}


def norm_team(name):
    import re
    s = str(name).lower().replace("&", " ").replace("saint", "st").replace("state", "st")
    s = re.sub(r"[.'’]", "", s)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def canonical_team(feed_name, schedule_names):
    """Schedule spelling for a feed name, or None.  `schedule_names`: normalised name -> schedule name."""
    alias = ALIASES.get(str(feed_name).strip().lower())
    if alias is not None and norm_team(alias) in schedule_names:
        return schedule_names[norm_team(alias)]
    return schedule_names.get(norm_team(feed_name))


def event_id(espn_id, gid):
    """Canonical event id: the ESPN id when known, else the schedule id."""
    ok = isinstance(espn_id, str) and espn_id and espn_id != "nan"
    return f"cbb:{espn_id}" if ok else f"cbb:g:{gid}"


def match_events(events, schedule):
    """events: frame [pl_event, away, home, commence_utc]; schedule: frame [gid, date, away, home, tip_utc, neutral, espn_id].
    -> frame per pl_event: gid, event_id, swapped, match (exact | unmatched | ambiguous), sched_tip, nearest (for review)."""
    names = {}
    for n in pd.unique(pd.concat([schedule.away, schedule.home])):
        names[norm_team(n)] = n
    by_day, by_pair = {}, {}
    for r in schedule.itertuples():
        by_day.setdefault((r.date, frozenset((r.away, r.home))), []).append(r)
        by_pair.setdefault(frozenset((r.away, r.home)), []).append(r)
    out = []
    for e in events.itertuples():
        a, h = canonical_team(e.away, names), canonical_team(e.home, names)
        day = str(pd.Timestamp(e.commence_utc).tz_convert("America/New_York").date())
        hits = by_day.get((day, frozenset((a, h))), []) if a and h else []
        if not hits and a and h:                                  # a feed placeholder time can fall on the next calendar day
            hits = [r for r in by_pair.get(frozenset((a, h)), []) if isinstance(r.tip_utc, str)
                    and abs(pd.Timestamp(r.tip_utc) - pd.Timestamp(e.commence_utc)) <= pd.Timedelta(hours=12)]
        row = {"pl_event": e.pl_event, "gid": None, "event_id": None, "swapped": False, "match": "unmatched", "sched_tip": None,
               "neutral": None, "nearest": None}
        if len(hits) == 1:
            r = hits[0]
            row.update(gid=r.gid, event_id=event_id(r.espn_id, r.gid), swapped=(h == r.away), match="exact", sched_tip=r.tip_utc,
                       neutral=int(r.neutral))
        elif len(hits) > 1:
            row["match"] = "ambiguous"
        else:                                                     # for the log only, never used as a match
            best = max(((difflib.SequenceMatcher(None, f"{norm_team(e.away)}|{norm_team(e.home)}", f"{norm_team(r.away)}|{norm_team(r.home)}").ratio(), r.gid)
                        for r in schedule[schedule.date == day].itertuples()), default=(0, None))
            row["nearest"] = f"{best[1]} ({best[0]:.2f})" if best[1] else None
        out.append(row)
    return pd.DataFrame(out)


def schedule_from_predictions(path):
    """One row per game from the append-only prediction log, using its latest tip time."""
    p = pd.read_csv(path, dtype=str).sort_values("run_ts_utc")
    s = p.drop_duplicates("muid", keep="last")
    tips = p.dropna(subset=["tip_utc"]).drop_duplicates("muid", keep="last").set_index("muid").tip_utc
    return pd.DataFrame({"gid": s.muid.values, "date": s.game_date.values, "away": s.team1_away.values, "home": s.team2_home.values,
                         "tip_utc": s.muid.map(tips).values, "neutral": s.neutral.astype(float).astype(int).values, "espn_id": s.espn_id.values})


def load_archive(pl_dir, files=None):
    """Every raw poll row, with its file and row number so each quote can be traced to the raw archive."""
    pl_dir = Path(pl_dir)
    paths = files or [p for p in [pl_dir / "quotes.csv"] + sorted((pl_dir / "daily").glob("*.csv.gz")) if p.exists()]
    frames = []
    for p in paths:
        try:
            f = pd.read_csv(p)
        except EOFError:                                          # the collector is appending to the newest file
            continue
        frames.append(f.assign(raw_file=p.name, raw_row=np.arange(2, len(f) + 2)))
    return pd.concat(frames, ignore_index=True)


def implied(price):
    price = np.asarray(price, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(price < 0, -price / (100 - price), 100 / (price + 100))


def orient(raw, matched):
    """Put every quote in the schedule's orientation.  home_point / price1 belong to the schedule's home team (Over for totals).
    The raw point and prices stay in raw_point, raw_price1, raw_price2."""
    q = raw.merge(matched, on="pl_event", how="left")
    q["raw_point"], q["raw_price1"], q["raw_price2"] = q.point, q.price1, q.price2
    sw = q.swapped.fillna(False).astype(bool)
    sp, ml = q.market.eq("spread"), q.market.eq("moneyline")
    q["point"] = np.where(sw & sp, -q.point, q.point)
    flip = sw & (sp | ml)
    q["price1"], q["price2"] = np.where(flip, q.raw_price2, q.raw_price1), np.where(flip, q.raw_price1, q.raw_price2)
    return q


def _reversed(p, ref):
    """The quote looks like the reference with its sign changed."""
    return (np.abs(p) >= MIN_FLIP) & (np.sign(p) != np.sign(ref)) & (np.abs(p + ref) <= FLIP_MATCH) & (np.abs(p - ref) >= 2 * MIN_FLIP - 1)


def validate(q, projections=None, retrospective=True):
    """q: oriented quotes (spread and total rows are judged; other markets are dropped).
    projections: optional Series gid -> pregame projected home spread (negative = home favoured), used to hold a suspicious
    opener when no other book is up yet.  -> q with status, reasons, flags, consensus, consensus_n."""
    q = q[q.market.isin(MARKETS)].copy()
    q["ts"] = pd.to_datetime(q.obs_ts_utc, utc=True)
    q["feed_tip"] = pd.to_datetime(q.commence_utc, utc=True)
    q["s_tip"] = pd.to_datetime(q.sched_tip, utc=True)
    q["book_ts"] = pd.to_datetime(q.book_ts_utc.astype(str).str[:19] + "Z", utc=True, errors="coerce")
    q["orig_order"] = np.arange(len(q))
    n = len(q)
    inv, quar, flag = {}, {}, {}

    # identity
    inv["EVENT_NOT_MATCHED"] = q["match"].ne("exact").values
    key = ["obs_ts_utc", "pl_event", "book", "market"]
    same = q.duplicated(key, keep=False)
    exact = q.duplicated(key + ["raw_point", "raw_price1", "raw_price2"], keep="first")
    inv["DUPLICATE_ROW"] = exact.values
    quar["CONFLICTING_DUPLICATE"] = (same & ~q.duplicated(key + ["raw_point", "raw_price1", "raw_price2"], keep=False)).values
    ids = q[q.gid.notna()].groupby("gid").pl_event.nunique()
    flag["SECOND_FEED_EVENT"] = q.gid.map(ids).fillna(1).gt(1).values

    # time
    first_tip = q[["feed_tip", "s_tip"]].min(axis=1)
    last_tip = q[["feed_tip", "s_tip"]].max(axis=1)
    inv["AFTER_TIP"] = (q.ts >= last_tip).values
    quar["TIP_TIME_CONFLICT"] = ((q.ts >= first_tip) & (q.ts < last_tip)).values
    age = (q.ts - q.book_ts).dt.total_seconds() / 60
    q["book_age_min"] = age.round(1)
    flag["BOOK_UPDATE_OLD"] = ((age >= STALE_FLAG_MIN) & (age < STALE_QUARANTINE_MIN)).values
    quar["STALE_MARKET"] = (age >= STALE_QUARANTINE_MIN).values

    # prices and points
    p1, p2 = pd.to_numeric(q.price1, errors="coerce"), pd.to_numeric(q.price2, errors="coerce")
    inv["PRICE_MISSING_OR_IMPOSSIBLE"] = (p1.isna() | p2.isna() | (p1.abs() < 100) | (p2.abs() < 100)).values
    hold = implied(p1) + implied(p2) - 1
    quar["OPPOSING_PRICES_INCONSISTENT"] = ((hold < HOLD_RANGE[0]) | (hold > HOLD_RANGE[1])) & ~inv["PRICE_MISSING_OR_IMPOSSIBLE"]
    lo, hi = q.market.map(lambda m: POINT_RANGE[m][0]), q.market.map(lambda m: POINT_RANGE[m][1])
    pt = pd.to_numeric(q.point, errors="coerce")
    bad_pt = pt.isna() | ((pt * 2) % 1 != 0)
    inv["POINT_MISSING_OR_IMPOSSIBLE"] = bad_pt.values
    if "away_point" in q:                                         # recorded by newer collectors only
        ap = pd.to_numeric(q.away_point, errors="coerce")
        rp = pd.to_numeric(q.raw_point, errors="coerce")
        inv["OPPOSING_SPREADS_DISAGREE"] = (q.market.eq("spread") & ap.notna() & (ap != -rp)).values

    # contemporaneous consensus: median of the OTHER books at the same poll
    w = q[~pd.Series(inv["DUPLICATE_ROW"], index=q.index)].pivot_table(index=["pl_event", "market", "obs_ts_utc"], columns="book", values="point", aggfunc="first")
    med, cnt = {}, {}
    for b in w.columns:
        o = w.drop(columns=b)
        med[b], cnt[b] = o.median(axis=1), o.notna().sum(axis=1)
    idx = pd.MultiIndex.from_frame(q[["pl_event", "market", "obs_ts_utc", "book"]])
    if med:
        m = pd.concat(med, axis=1).stack().rename("c") if len(w.columns) else pd.Series(dtype=float)
        k = pd.concat(cnt, axis=1).stack().rename("n")
        m.index.names = k.index.names = ["pl_event", "market", "obs_ts_utc", "book"]
        q["consensus"], q["consensus_n"] = m.reindex(idx).values, k.reindex(idx).fillna(0).astype(int).values
    else:
        q["consensus"], q["consensus_n"] = np.nan, 0
    diff = (q.point - q.consensus).abs()
    isp, itot = q.market.eq("spread"), q.market.eq("total")
    n2 = q.consensus_n >= 2
    period = itot & (q.consensus_n >= 1) & (q.point < WRONG_PERIOD * q.consensus)
    inv["WRONG_MARKET_PERIOD"] = period.values
    # a book cannot be "wrong" because of another book's wrong-period number: the median of 2+ protects it, one book does not
    lim, ext = q.market.map(OUTLIER), q.market.map(EXTREME)
    flag["MARKET_OUTLIER"] = (n2 & (diff >= lim) & (diff < ext)).values
    rev_now = isp & _reversed(q.point, q.consensus)
    inv["SPREAD_SIGN_REVERSED"] = (rev_now & n2).values
    quar["POSSIBLE_SIGN_REVERSAL"] = (rev_now & (q.consensus_n == 1)).values
    quar["EXTREME_OUTLIER"] = (n2 & (diff >= ext) & ~period & ~rev_now).values
    if projections is not None:
        proj = q.gid.map(projections)
        quar["SIGN_DISAGREES_WITH_PROJECTION"] = (isp & (q.consensus_n == 0) & (proj.abs() >= MIN_FLIP) & (q.point.abs() >= MIN_FLIP)
                                                  & (np.sign(proj) != np.sign(q.point)) & ((q.point - proj).abs() >= 10)).values

    # same book's own series
    q = q.sort_values(["pl_event", "book", "market", "ts", "orig_order"])
    order = q.orig_order.values
    g = q.groupby(["pl_event", "book", "market"], sort=False)
    prev = g.point.shift()
    jump = (q.point - prev).abs() >= q.market.map(JUMP)
    flag["ABNORMAL_MOVE"] = pd.Series(jump.values, index=order).sort_index().values
    q = q.sort_values("orig_order")

    if retrospective:
        # confirm or clear a reversal from the same book's own correction plus at least one other book
        sp = q[isp.values & (q["match"] == "exact").values]
        confirmed = np.zeros(n, bool)
        for (_, book), part in sp.groupby(["pl_event", "book"], sort=False):
            part = part.sort_values("ts")
            runs = part.point.ne(part.point.shift()).cumsum()
            firsts = part.groupby(runs).first()
            if len(firsts) < 2:
                continue
            for i in range(len(firsts) - 1):
                a, b = firsts.iloc[i], firsts.iloc[i + 1]
                if not (_reversed(a.point, b.point) and (b.ts - a.ts) <= pd.Timedelta(hours=CORRECTION_HOURS)):
                    continue
                others = q[(q.pl_event.values == a.pl_event) & isp.values & (q.book.values != book)]
                near = others[(others.ts - a.ts).abs() <= pd.Timedelta(hours=CORRECTION_HOURS)]
                if near.empty:
                    continue
                ref = near.sort_values("ts").groupby("book").point.first().median()
                # whichever of the two numbers disagrees in sign with the other books is the wrong one
                wrong = i + 1 if np.sign(ref) == np.sign(a.point) else i
                rows = part[runs == firsts.index[wrong]]
                if _reversed(firsts.iloc[wrong].point, ref):
                    confirmed[rows.orig_order.values] = True
        inv["SPREAD_SIGN_REVERSED"] = inv["SPREAD_SIGN_REVERSED"] | confirmed
        # clear a one-book disagreement when the other books then moved to this book's side of pick'em
        maybe = np.flatnonzero(quar["POSSIBLE_SIGN_REVERSAL"] & ~confirmed)
        cleared = np.zeros(n, bool)
        for i in maybe:
            r = q.iloc[i]
            later = q[(q.pl_event.values == r.pl_event) & isp.values & (q.book.values != r.book) & (q.ts > r.ts).values
                      & (q.ts <= r.ts + pd.Timedelta(hours=CORRECTION_HOURS)).values]
            if len(later):
                ref = later.sort_values("ts").groupby("book").point.last().median()
                cleared[i] = np.sign(ref) == np.sign(r.point) and abs(ref - r.point) <= FLIP_MATCH
        quar["POSSIBLE_SIGN_REVERSAL"] = quar["POSSIBLE_SIGN_REVERSAL"] & ~cleared
        flag["REVERSAL_CHECK_CLEARED"] = cleared

    # Moneylines carry the same swap when a feed swaps the teams; they are not judged here.
    def join(d, mask=None):
        text = np.full(n, "", dtype=object)
        for name, hit in d.items():
            hit = np.asarray(hit, dtype=bool)
            text[hit] = np.where(text[hit] == "", name, text[hit] + "|" + name)
        return text

    ri, rq = join(inv), join(quar)
    q["status"] = np.where(ri != "", INVALID, np.where(rq != "", QUARANTINED, VALID))
    q["reasons"] = np.where(ri != "", ri, rq)
    q["flags"] = join(flag)
    q["rules"] = RULES_VERSION + ("" if retrospective else "-live")
    return q.drop(columns=["orig_order"])


def select_entry(quotes, logged, tip):
    """quotes: one game, one book, one market, validated.  The original entry is the first quote seen at or after the
    prediction and before tip, whatever its status; it is never replaced silently.
    -> dict(original, verified, basis) with basis ORIGINAL | SUBSTITUTED_NEXT_VALID | NO_VERIFIED_QUOTE | NO_QUOTE."""
    logged, tip = pd.Timestamp(logged), pd.Timestamp(tip)
    w = quotes[(quotes.ts >= logged) & (quotes.ts < tip)].sort_values("ts")
    if w.empty:
        return {"original": None, "verified": None, "basis": "NO_QUOTE"}
    first, ok = w.iloc[0], w[w.status == VALID]
    if first.status == VALID:
        return {"original": first, "verified": first, "basis": "ORIGINAL"}
    return {"original": first, "verified": ok.iloc[0] if len(ok) else None, "basis": "SUBSTITUTED_NEXT_VALID" if len(ok) else "NO_VERIFIED_QUOTE"}


def select_close(quotes, logged, tip):
    """Last VALID quote before tip (after the prediction), or None."""
    w = quotes[(quotes.ts > pd.Timestamp(logged)) & (quotes.ts < pd.Timestamp(tip)) & (quotes.status == VALID)]
    return w.sort_values("ts").iloc[-1] if len(w) else None


def quote_at(quotes, when, tip, max_wait_min=30):
    """First VALID quote seen at or after `when` (the price a bettor acting then would meet), within max_wait_min."""
    when, tip = pd.Timestamp(when), pd.Timestamp(tip)
    w = quotes[(quotes.ts >= when) & (quotes.ts < tip) & (quotes.ts <= when + pd.Timedelta(minutes=max_wait_min)) & (quotes.status == VALID)]
    return w.sort_values("ts").iloc[0] if len(w) else None


def run(pl_dir, predictions_csv, projections=None, retrospective=True, files=None):
    raw = load_archive(pl_dir, files)
    ev = raw.sort_values("obs_ts_utc").drop_duplicates("pl_event", keep="last")[["pl_event", "away", "home", "commence_utc"]]
    matched = match_events(ev, schedule_from_predictions(predictions_csv))
    return validate(orient(raw, matched), projections, retrospective), matched


def incident_log(v):
    """One row per run of non-VALID quotes (same event, book, market, status, reasons), with the original numbers kept."""
    b = v[(v.status != VALID)].sort_values(["pl_event", "book", "market", "ts"])
    if b.empty:
        return pd.DataFrame()
    k = b[["pl_event", "book", "market", "status", "reasons", "raw_point"]].astype(str).agg("~".join, axis=1)
    b = b.assign(block=(k != k.shift()).cumsum())
    return b.groupby("block").agg(gid=("gid", "first"), pl_event=("pl_event", "first"), feed_away=("away", "first"), feed_home=("home", "first"),
                                  book=("book", "first"), market=("market", "first"), status=("status", "first"), reasons=("reasons", "first"),
                                  raw_point=("raw_point", "first"), raw_price1=("raw_price1", "first"), raw_price2=("raw_price2", "first"),
                                  consensus=("consensus", "median"), first_seen_utc=("obs_ts_utc", "min"), last_seen_utc=("obs_ts_utc", "max"),
                                  polls=("ts", "size"), raw_file=("raw_file", "first"), raw_row=("raw_row", "first"), rules=("rules", "first")).reset_index(drop=True)
