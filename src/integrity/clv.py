"""Price-adjusted closing-line value.

A point is not worth the same everywhere, so the closing market is first turned into a no-vig chance and then moved from the
closing number to the entry number with a table of how often past games landed in between (point_value.json: Division I
closing lines 2015-16 to 2025-26, by favorite/underdog or over/under and by size of line)."""
import json
import math
from pathlib import Path

TABLE = Path(__file__).with_name("point_value.json")
_t = None


def table():
    global _t
    if _t is None:
        _t = json.loads(TABLE.read_text())
    return _t


def implied(a):
    return -a / (100 - a) if a < 0 else 100 / (a + 100)


def fair(price, other):
    """No-vig chance of the backed side from both prices (proportional method)."""
    x, y = implied(price), implied(other)
    return x / (x + y)


def _logit(p):
    return math.log(p / (1 - p))


def _at(row, steps, d):
    d = max(steps[0], min(steps[-1], d))
    i = min(int((d - steps[0]) / 0.5), len(steps) - 2)
    f = (d - steps[i]) / 0.5
    return row[i] * (1 - f) + row[i + 1] * f


def shares(market, kind, size, d):
    t = table()[market]
    name = next(n for n, hi in zip(t["names"], t["upper"]) if size <= hi)
    r = t["rows"][f"{kind}|{name}"]
    return _at(r["win"], t["steps"], d), _at(r["push"], t["steps"], d)


def value(market, kind, entry_line, entry_price, close_line, close_price, close_other):
    """-> points gained, no-vig chance at the close and at the entry number, break-even and expected profit per unit.
    Lines are the backed side's own numbers for spreads and the posted totals for totals.  None if anything is missing."""
    if any(v is None or not math.isfinite(v) for v in (entry_line, entry_price, close_line, close_price, close_other)):
        return None
    d = entry_line - close_line if market == "spread" else (close_line - entry_line if kind == "over" else entry_line - close_line)
    q = fair(close_price, close_other)
    w0, p0 = shares(market, kind, abs(close_line), 0)
    w1, p1 = shares(market, kind, abs(close_line), d)
    c = 1 / (1 + math.exp(-(_logit(q) + _logit(w1 / (1 - p1)) - _logit(w0 / (1 - p0)))))
    push = min(2 * p1, .12) if float(entry_line).is_integer() else 0.0      # half the archive's closes are whole numbers
    pay = entry_price / 100 if entry_price > 0 else 100 / -entry_price
    return {"points": d, "close_fair": q, "entry_fair": c, "break_even": 1 / (1 + pay), "ev": (1 - push) * (c * pay - (1 - c))}


def american(p):
    return -100 * p / (1 - p) if p >= .5 else 100 * (1 - p) / p
