"""Independent grading.  Results come only from the final score, the side, the line, the American price and the stake.
No recorded win/loss or profit field is ever read, and no missing price is ever assumed."""
import math

WIN, LOSS, PUSH, VOID, UNRESOLVED, NO_LINE, NO_PRICE = "W", "L", "P", "VOID", "UNRESOLVED", "UNGRADABLE_NO_LINE", "UNGRADABLE_NO_PRICE"
SETTLED = (WIN, LOSS, PUSH)
BREAK_EVEN_110 = 110 / 210


def number(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def payout(american):
    """Profit on one unit at an American price, or None if the price is missing or impossible."""
    p = number(american)
    if p is None or abs(p) < 100:
        return None
    return p / 100 if p > 0 else 100 / -p


def break_even(american):
    pay = payout(american)
    return None if pay is None else 1 / (1 + pay)


def margin_against(market, side, line, away_pts, home_pts):
    """Points by which the bet beat its line.  side: home | away | over | under.  `line` is the backed side's own number
    for spreads (−9.5 = laying 9.5) and the posted total for totals."""
    if market == "spread":
        own = (home_pts - away_pts) if side == "home" else (away_pts - home_pts)
        return own + line
    if market == "total":
        total = home_pts + away_pts
        return total - line if side == "over" else line - total
    raise ValueError(f"unknown market {market}")


def grade(market, side, line, price, away_pts, home_pts, stake=1.0, void=False):
    """-> (outcome, profit).  Profit is None unless the bet settles at a usable price.
    A win or loss without a price is not graded as money: the outcome says so instead of assuming a price."""
    if side not in {"spread": ("home", "away"), "total": ("over", "under")}[market]:
        raise ValueError(f"side {side} does not fit market {market}")
    if void:
        return VOID, 0.0
    a, h = number(away_pts), number(home_pts)
    if a is None or h is None:
        return UNRESOLVED, None
    ln = number(line)
    if ln is None:
        return NO_LINE, None
    pay = payout(price)
    if pay is None:
        return NO_PRICE, None
    m = margin_against(market, side, ln, a, h)
    if m == 0:
        return PUSH, 0.0
    return (WIN, round(stake * pay, 6)) if m > 0 else (LOSS, -float(stake))


def summary(rows, outcome="outcome", profit="profit", price="price"):
    """W/L/P/void counts, units and return.  Ungradable rows are counted, never priced."""
    out = {k: 0 for k in ("bets", "wins", "losses", "pushes", "voids", "unresolved", "no_line", "no_price")}
    units, be, worst, peak, run = 0.0, [], 0.0, 0.0, 0.0
    names = {WIN: "wins", LOSS: "losses", PUSH: "pushes", VOID: "voids", UNRESOLVED: "unresolved", NO_LINE: "no_line", NO_PRICE: "no_price"}
    for r in rows:
        o = r.get(outcome)
        if o not in names:
            continue
        out[names[o]] += 1
        if o in SETTLED:
            out["bets"] += 1
            units += r[profit]
            run += r[profit]
            peak = max(peak, run)
            worst = max(worst, peak - run)
            b = break_even(r.get(price))
            if b is not None:
                be.append(b)
    n = out["wins"] + out["losses"]
    out.update(units=round(units, 4), win_pct=100 * out["wins"] / n if n else None, roi_pct=100 * units / out["bets"] if out["bets"] else None,
               break_even_pct=100 * sum(be) / len(be) if be else None, max_drawdown=round(worst, 4))
    return out
