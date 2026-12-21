"""The live record, graded independently: bets for every record and line, the reconciliation with the original ledgers, and
summaries with date-clustered ranges.  Used by the audit scripts and by the hub export."""
import numpy as np
import pandas as pd

from . import grading as G
from . import quotes as IQ
from . import records as R

SEED = 20261221


def date_boot(profit, dates, n=10000, seed=SEED):
    """Resample whole dates.  -> 95% range of return per bet in percent, and the draws."""
    d = pd.DataFrame({"p": np.asarray(profit, float), "d": np.asarray(dates)}).groupby("d").p.agg(["sum", "size"]).to_numpy()
    rng = np.random.default_rng(seed)
    i = rng.integers(0, len(d), (n, len(d)))
    r = 100 * d[i, 0].sum(1) / d[i, 1].sum(1)
    return np.percentile(r, [2.5, 97.5]), r


def wilson(w, n, z=1.959964):
    if not n:
        return None, None
    p = w / n
    c, h = p + z * z / (2 * n), z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return 100 * (c - h) / (1 + z * z / n), 100 * (c + h) / (1 + z * z / n)


def build_bets(fwd, v, fin):
    """v: validated quotes.  fin: gid -> (away, home)."""
    logs = {m: pd.read_csv(fwd / c["log"], dtype=str) for m, c in R.MODELS.items()}
    spread_q, total_q = R.by_game(v, "spread"), R.by_game(v, "total")
    espn_q, espn_rows = R.espn_totals(fwd / "lines.csv", logs["totals_v1"], v)

    chosen = {m: R.select(m, logs[m]) for m in logs}
    bets = {"spread_v1": R.attach("spread_v1", chosen["spread_v1"], spread_q, fin),
            "totals_v1": R.attach("totals_v1", chosen["totals_v1"], espn_q, fin)}
    bets["totals_v1_fanduel"] = R.attach("totals_v1", chosen["totals_v1"], total_q, fin, book="FanDuel")

    # DraftKings open and close from ESPN's post-game record: a benchmark, not an observed price
    ln = pd.read_csv(fwd / "lines.csv", dtype={"espn_id": str})
    post = ln[(ln.observed == "post_game") & ln.provider.isin(["DraftKings", "Draft Kings"])].drop_duplicates("espn_id", keep="last").set_index("espn_id")
    t = bets["totals_v1"]
    t["espn_id"] = t.event_id.str.replace("cbb:", "", regex=False)
    for k in ("open", "close"):
        over = t.side == "over"
        t[f"dk_{k}_line"] = t.espn_id.map(post[f"{k}_total"])
        t[f"dk_{k}_price"] = np.where(over, t.espn_id.map(post[f"{k}_over"]), t.espn_id.map(post[f"{k}_under"]))
        t[f"dk_{k}_other_price"] = np.where(over, t.espn_id.map(post[f"{k}_under"]), t.espn_id.map(post[f"{k}_over"]))
        g = [G.grade("total", s, l, p, a, h) for s, l, p, a, h in zip(t.side, t[f"dk_{k}_line"], t[f"dk_{k}_price"], t.away_pts, t.home_pts)]
        t[f"dk_{k}_outcome"], t[f"dk_{k}_profit"] = [x[0] for x in g], [x[1] for x in g]
    return bets, logs, espn_rows


def reconcile(bets, led, track):
    """led: the original spread ledger (private CSV) as a frame.  track: the hub's original totals record, or None."""
    # ------------------------------------------------------------------ reconciliation against the original grades
    rows = []


    def add(model, record, line, bet, old_grade, old_profit, new_grade, new_profit, old_line, new_line, source, evidence, fix):
        rows.append({"model": model, "record": record, "graded_at": line, "event_id": bet["event_id"], "game_date": bet["game_date"], "away": bet["away"], "home": bet["home"],
                     "pick": bet["pick"], "signal": bet["signal"], "away_pts": bet["away_pts"], "home_pts": bet["home_pts"],
                     "original_line": old_line, "independent_line": new_line, "original_grade": old_grade, "independent_grade": new_grade,
                     "original_profit": old_profit, "corrected_profit": new_profit,
                     "profit_change": None if new_profit is None or old_profit is None else round(new_profit - old_profit, 4),
                     "discrepancy_source": source, "evidence": evidence, "dashboard_needs_correction": fix})


    s = bets["spread_v1"].set_index(["gid", "record"])
    for o in led[(led.qualifies == 1) & led.record.isin(["original", "gameday"]) & led.settled_utc.notna() & led.first_result.notna()].itertuples():
        b = s.loc[(o.gid, o.record)]
        for k, new in (("first", "entry"), ("last", "close")):
            home = getattr(o, f"{k}_home_spread")
            old_line = home if b.side == "home" else -home
            ng, npf = b[f"{new}_outcome"], b[f"{new}_profit"]
            npf = None if pd.isna(npf) else npf
            src, ev = [], []
            if (o.away_pts, o.home_pts) != (b.away_pts, b.home_pts):
                src.append("FINAL_SCORE_REVISED")
                ev.append(f"ledger settled at {o.away_pts:.0f}-{o.home_pts:.0f}; the score source now shows {b.away_pts}-{b.home_pts}")
            if new == "entry" and b.entry_basis == "NO_QUOTE":
                src.append("NO_QUOTE_FOR_THIS_GAME")
                ev.append("no FanDuel spread for this game between the prediction and tip after exact event matching")
            elif new == "entry" and b.entry_basis != "ORIGINAL":
                src.append(b.first_seen_reasons)
                ev.append(f"first quote {b.first_seen_line:+g} seen {b.first_seen_seen_utc} is {b.first_seen_status} ({b.first_seen_raw}); entry uses the next verified quote {b.entry_line:+g} seen {b.entry_seen_utc} ({b.entry_raw})")
            elif old_line != b[f"{new}_line"] or getattr(o, f"{k}_price") != b[f"{new}_price"]:
                src.append("DIFFERENT_QUOTE_SELECTED")
                ev.append(f"ledger {old_line:+g} at {getattr(o, f'{k}_price'):+g} seen {getattr(o, f'{k}_seen_utc')}; verified {b[f'{new}_line']:+g} at {b[f'{new}_price']:+g} seen {b[f'{new}_seen_utc']}")
            old_g, old_p = getattr(o, f"{k}_result"), getattr(o, f"{k}_units")
            changed = old_g != ng or npf is None or abs(old_p - npf) > 1e-3
            add("spread_v1", o.record, "FanDuel first line" if k == "first" else "FanDuel last line", {**b.to_dict(), "record": o.record}, old_g, old_p, ng, npf,
                old_line, b[f"{new}_line"], "|".join(src) or "NONE", "; ".join(ev) or "regraded from score, line and price; same result", changed)

    tt = bets["totals_v1"].set_index(["gid", "record"])
    tf = bets["totals_v1_fanduel"].set_index(["gid", "record"])
    for o in (track or {"bets": []})["bets"]:
        b = tt.loc[(o["gid"], "original")]
        f = tf.loc[(o["gid"], "original")]
        for k, label in (("dk_open", "DraftKings open (ESPN post-game record)"), ("dk_close", "DraftKings close (ESPN post-game record)"), ("fanduel", "FanDuel first line")):
            if k not in o:
                continue
            if k == "fanduel":
                nl, ng, npf, basis = f.entry_line, f.entry_outcome, f.entry_profit, f.entry_basis
                ev = "" if basis == "ORIGINAL" else f"first quote is {f.first_seen_status} ({f.first_seen_reasons})"
            else:
                nl, ng, npf, ev = b[f"{k}_line"], b[f"{k}_outcome"], b[f"{k}_profit"], ""
            npf = None if pd.isna(npf) else npf
            changed = o[k]["result"] != ng or npf is None or abs(o[k]["units"] - npf) > 1e-3
            src = "NONE"
            if changed or o[k]["line"] != nl:
                src = "DIFFERENT_QUOTE_SELECTED" if o[k]["line"] != nl else "PRICE_ASSUMED_BY_ORIGINAL" if o[k]["price"] is None else "GRADE_DIFFERS"
                if k == "fanduel" and o[k]["line"] != nl:
                    ev = f"original {o[k]['line']} at {o[k]['price']} seen {o[k].get('seen_utc')}; verified {nl} at {f.entry_price} seen {f.entry_seen_utc} ({f.entry_raw}). {ev}".strip()
            add("totals_v1", "original", label, b.to_dict(), o[k]["result"], o[k]["units"], ng, npf, o[k]["line"], nl, src, ev or "regraded from score, line and price; same result", changed)
        # the entry record in the December 21 brief (first DraftKings line in the hourly log after the prediction)
        flags = b.entry_flags if isinstance(b.entry_flags, str) else ""
        npf = None if pd.isna(b.entry_profit) else b.entry_profit
        basis = b.entry_basis
        add("totals_v1", "original", "DraftKings first logged line (audit brief, Dec 21)", b.to_dict(), None, None, b.entry_outcome, npf, None, b.entry_line,
            "PRICE_VERIFIED_FROM_SECOND_ARCHIVE" if "PROPLINE" in flags else ("NONE" if basis == "ORIGINAL" else basis),
            flags or ("no DraftKings line in the log between the prediction and tip" if basis == "NO_QUOTE" else "graded from score, line and price"), False)
    # bets the original record left out although a verified pregame quote exists
    have = {(x["model"], x["record"], x["graded_at"], x["event_id"]) for x in rows}
    for m, key, record, label, line, why in (
            ("spread_v1", "spread_v1", "original", "FanDuel first line", "entry", "EVENT_NOT_MATCHED_BY_LIVE_CODE"), ("spread_v1", "spread_v1", "original", "FanDuel last line", "close", "EVENT_NOT_MATCHED_BY_LIVE_CODE"),
            ("spread_v1", "spread_v1", "gameday", "FanDuel first line", "entry", "EVENT_NOT_MATCHED_BY_LIVE_CODE"), ("spread_v1", "spread_v1", "gameday", "FanDuel last line", "close", "EVENT_NOT_MATCHED_BY_LIVE_CODE"),
            ("totals_v1", "totals_v1_fanduel", "original", "FanDuel first line", "entry", "QUOTE_AGED_OUT_OF_HUB_WINDOW")):
        x = bets[key]
        for b in x[(x.record == record) & x[f"{line}_outcome"].isin(G.SETTLED)].to_dict("records"):
            if (m, record, label, b["event_id"]) not in have:
                add(m, record, label, b, None, None, b[f"{line}_outcome"], b[f"{line}_profit"], None, b[f"{line}_line"], "BET_MISSING_FROM_ORIGINAL:" + why,
                    f"verified {b[f'{line}_line']:+g} at {b[f'{line}_price']:+g} seen {b[f'{line}_seen_utc']} ({b[f'{line}_raw']})", True)
    rec = pd.DataFrame(rows)
    return rec


KEYS = {"spread_v1": ["entry", "delay5", "delay15", "delay30", "delay60", "close"], "totals_v1": ["entry", "close", "dk_open", "dk_close"],
        "totals_v1_fanduel": ["entry", "delay5", "delay15", "delay30", "delay60", "close"]}


def summaries(bets):
    res = {}
    for m, d in bets.items():
        res[m] = {}
        for record in R.RECORDS:
            x = d[d.record == record].sort_values(["tip_utc", "gid"])
            res[m][record] = {"qualified": len(x), "played": int(x.home_pts.notna().sum())}
            for k in KEYS[m]:
                y = x[x.home_pts.notna()]
                z = G.summary(y.to_dict("records"), f"{k}_outcome", f"{k}_profit", f"{k}_price")
                ok = y[y[f"{k}_outcome"].isin(G.SETTLED)]
                if len(ok):
                    ci, _ = date_boot(ok[f"{k}_profit"], ok.game_date)
                    lo, hi = wilson(z["wins"], z["wins"] + z["losses"])
                    z.update(roi_lo=ci[0], roi_hi=ci[1], win_lo=lo, win_hi=hi, days=int(ok.game_date.nunique()), first=ok.game_date.min(), last=ok.game_date.max(),
                             average_decimal=float(np.mean([1 + G.payout(p) for p in ok[f"{k}_price"]])))
                res[m][record][k] = z
    return res
