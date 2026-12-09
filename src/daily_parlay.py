"""A same-book cross-game moneyline candidate priced from the saved straight prices."""
from datetime import datetime, timedelta
from itertools import combinations
from math import prod

BOOKS = ("FanDuel", "DraftKings", "BetMGM")
MIN_PRICE, MAX_PRICE = 1 + 100 / 135, 2.25
MAX_AGE = timedelta(minutes=10)
SHORTLIST = 24
MIN_LEG_PRICE = 1.10   # no leg shorter than -1000: it adds risk without adding price
MIN_LEG_EV = 0.0       # every leg must be at least break-even by its Torvik win probability


def decimal_price(american):
    if american is None or abs(american) < 100:
        return None
    return 1 + (american / 100 if american > 0 else 100 / -american)


def daily_parlay(slate, quotes, now_utc, date):
    now = datetime.fromisoformat(now_utc)
    games = {g["gid"]: g for g in slate if g["date"] == date and g["tip_utc"]
             and datetime.fromisoformat(g["tip_utc"]) > now}
    latest = {}
    for quote in quotes:
        book, gid = quote["book"], quote["gid"]
        if book not in BOOKS or gid not in games or quote["mkt"] != "moneyline":
            continue
        observed = datetime.fromisoformat(quote["last"])
        tip = datetime.fromisoformat(games[gid]["tip_utc"])
        if not 0 <= (now - observed).total_seconds() <= MAX_AGE.total_seconds() or observed >= tip:
            continue
        key = (book, gid)
        if key not in latest or quote["last"] > latest[key]["last"]:
            latest[key] = quote

    for book in BOOKS:
        candidates = []
        for (source, gid), quote in latest.items():
            if source != book:
                continue
            game = games[gid]
            for side, field in (("home", "p1"), ("away", "p2")):
                american = quote[field]
                price = decimal_price(american)
                win_prob = game.get(f"t_{side}_wp")
                if (price and MIN_LEG_PRICE <= price <= MAX_PRICE and win_prob is not None and 0 < win_prob <= 100
                        and price * win_prob / 100 - 1 >= MIN_LEG_EV):
                    candidates.append({
                        "gid": gid, "team": game[side], "opponent": game["away" if side == "home" else "home"],
                        "tip_utc": game["tip_utc"], "american": american, "decimal": price,
                        "probability": win_prob / 100, "ev": round(price * win_prob / 100 - 1, 4),
                        "observed_utc": quote["last"],
                    })
        candidates.sort(key=lambda x: (x["decimal"] * x["probability"], x["probability"]), reverse=True)
        shortlist = candidates[:SHORTLIST]
        best = None
        for leg_count in (3, 4, 5):
            for legs in combinations(shortlist, leg_count):
                if len({leg["gid"] for leg in legs}) != leg_count:
                    continue
                price = prod(leg["decimal"] for leg in legs)
                if not MIN_PRICE - 1e-12 <= price <= MAX_PRICE + 1e-12:
                    continue
                probability = prod(leg["probability"] for leg in legs)
                score = (price * probability, probability)
                if best is None or score > best[0]:
                    best = (score, legs, price)
        if best:
            (_, probability), legs, price = best
            american = 100 * (price - 1) if price >= 2 else -100 / (price - 1)
            return {"book": book, "date": date, "american": round(american),
                    "probability": round(probability, 4), "ev": round(price * probability - 1, 4),
                    "legs": list(legs)}
    return None
