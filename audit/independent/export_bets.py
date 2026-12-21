"""Flat bet-level files for an outside reviewer, plus a dictionary.  They hold sportsbook quotes, so they stay in the private archive."""
import pandas as pd

from ia_common import CACHE, PRIV

DEST = PRIV / "handoff"
DEST.mkdir(exist_ok=True)
B = {}
for k in ("spread_v1", "totals_v1", "totals_v1_fanduel"):
    B[k] = pd.read_csv(PRIV / f"bets_{k}.csv").assign(bet_file=k)
live = pd.concat(B.values(), ignore_index=True)
points = {"entry": "FIRST_VERIFIED", "delay5": "DELAY_5_MIN", "delay15": "DELAY_15_MIN", "delay30": "DELAY_30_MIN", "delay60": "DELAY_60_MIN", "close": "LAST_BEFORE_TIP",
          "first_seen": "FIRST_SEEN_UNCHECKED", "dk_open": "ESPN_DK_OPEN", "dk_close": "ESPN_DK_CLOSE"}
keep = ["bet_file", "model", "record", "event_id", "game_date", "away", "home", "neutral", "tip_utc", "logged_utc", "ratings_snapshot", "signal", "side", "pick", "book", "later_change", "entry_basis", "away_pts", "home_pts"]
rows = []
for p, name in points.items():
    c = [f"{p}_{x}" for x in ("line", "price", "other_price", "seen_utc", "status", "reasons", "raw", "outcome", "profit")]
    d = live if p not in ("dk_open", "dk_close") else live[live.bet_file == "totals_v1"]
    d = d.reindex(columns=keep + c).rename(columns=lambda x: x.removeprefix(p + "_"))
    rows.append(d.assign(priced_at=name))
L = pd.concat(rows, ignore_index=True)[keep[:16] + ["entry_basis", "priced_at", "line", "price", "other_price", "seen_utc", "status", "reasons", "raw", "away_pts", "home_pts", "outcome", "profit"]]
L.to_csv(DEST / "live_bets.csv", index=False)
h = []
for k in "ABC":
    s = pd.read_parquet(CACHE / f"hist_{k}.parquet").query("abs(signal) >= 1")
    h.append(pd.DataFrame({"evaluation": k, "season": s.season, "date": s.date.dt.strftime("%Y-%m-%d"), "away": s.team1, "home": s.team2, "neutral": s.neutral, "game_type": s.game_type, "line_source": s.source,
                           "market_home_margin": s.mk, "actual_home_margin": s.actual, "signal": s.signal, "side": s.side.map({1.0: "home", -1.0: "away"}), "price": -110, "outcome": s.result.map({1.0: "W", -1.0: "L", 0.0: "P"}), "profit": s.profit}))
pd.concat(h, ignore_index=True).to_csv(DEST / "historical_spread_bets.csv", index=False)
pd.read_csv(PRIV / "clv_bets.csv").to_csv(DEST / "closing_line_value.csv", index=False)
pd.read_csv(PRIV / "LIVE_LEDGER_RECONCILIATION_full.csv").to_csv(DEST / "ledger_reconciliation_full.csv", index=False)
pd.read_csv(PRIV / "quote_incidents.csv").to_csv(DEST / "quote_incidents.csv", index=False)
(DEST / "README.md").write_text("""# Bet-level files

These hold sportsbook quotes from a paid feed. Use them for the audit and do not post them publicly.

| File | One row per |
|---|---|
| `live_bets.csv` | qualifying bet, record and pricing moment |
| `historical_spread_bets.csv` | bet in backtests A, B and C, 2018-19 to 2025-26 |
| `closing_line_value.csv` | live bet and closing market |
| `ledger_reconciliation_full.csv` | graded row in the hub's ledger or the corrected one |
| `quote_incidents.csv` | group of rejected or flagged quotes |

## live_bets.csv

- `bet_file`: `spread_v1` (FanDuel), `totals_v1` (DraftKings, from ESPN), `totals_v1_fanduel`. The two totals files cover the same bets at different books. Never add them.
- `record`: `original` is the earliest prediction logged for the game. `gameday` is the earliest on the day of the game. `earliest_qualifying` and `latest_pretip` are the other two. **The records share games. Never add them together.**
- `priced_at`: `FIRST_VERIFIED` is the entry used for every headline record. `FIRST_SEEN_UNCHECKED` is the raw first quote, kept even when it is wrong.
- `line`: the number for the side picked. A spread of -3.5 means the pick must win by 4. A total is the number itself.
- `price`: American odds paid. `other_price`: the opposite side at the same moment.
- `side`: `home`, `away`, `over` or `under`.
- `outcome`: `W`, `L`, `P` (push), `UNRESOLVED` (no final score yet), `UNGRADABLE_NO_LINE`, `UNGRADABLE_NO_PRICE`. `profit` is in units on a one-unit stake.
- `raw`: file and row of the quote in the private odds archive.

## historical_spread_bets.csv

- `market_home_margin` is the closing spread written as the home team's expected winning margin. A home bet wins when `actual_home_margin` is larger.
- Every price is an assumed -110.

`recalculate.py` rebuilds the headline records from these files using only Python's standard library.
""")
(DEST / "recalculate.py").write_text((PRIV.parents[2] / "audit/independent/recalculate.py").read_text())
print(len(L), "live rows,", sum(map(len, h)), "historical rows")
