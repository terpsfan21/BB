# Control groups and market benchmarks

**Both models pick better numbers than similar bets they passed on.** For spreads, the lead over controls also shows in results. For totals it does not, beyond what luck allows.

| Live measure | Model | Similar bets | 95% of draws | Draws at least as good |
|---|--:|--:|--:|--:|
| Spread: return | +12.7% | -5.0% | -22.3% to +12.5% | 2.3% |
| Spread: points gained by the close | +0.53 | -0.20 | -0.46 to +0.06 | 0.0% |
| Spread: value after price | -1.1% | -5.9% | -7.6% to -4.3% | 0.0% |
| Totals: return | -0.9% | -4.9% | -16.9% to +7.0% | 24.6% |
| Totals: points gained by the close | +0.59 | +0.10 | -0.13 to +0.33 | 0.0% |
| Totals: value after price | -2.1% | -4.1% | -5.1% to -3.1% | 0.0% |

- **Spread controls:** 660 sides of games V1 scored and did not flag, at FanDuel, matched on favorite or underdog, site, spread size and hours before tip. 103 of 105 bets matched on all four.
- **Totals controls:** 2,148 sides at DraftKings, matched on over or under, total size, hours before tip and month. 237 of 239 matched on all four.
- 10,000 draws with a fixed seed. The design was written into `market.py` before any control result was seen, and no other design was run. Prices sit within a few cents of -110, so odds were not a separate matching key.

## Is it just favorites?

No. 80% of the spread bets are favorites. They returned +13.1% and gained +0.37 points by the close. The 330 favorites V1 passed on returned -3.6% and gained -0.23.

## Eight past seasons

Matched on season, half of season, role, site and size, the corrected backtest returned +2.9% against -5.6% for controls, a lead of 8.5 points (z = 6.3). Controls lose roughly the vig. In 2025-26 the lead shrank to 1.2 points.

This is the best evidence that the spread signal is real. It says nothing about whether +2.9% survives the selection issues in `MODEL_SELECTION_BIAS.md`.

## Following the market instead

Six hours before tip, back the side the FanDuel line had already moved toward by a point or more:

| Market | W-L | Return | 95% range | Points gained | Value after price |
|---|--:|--:|--:|--:|--:|
| spread FanDuel | 77-74 | -2.1% | -20.7 to +14.0% | +0.07 | -3.7% |
| total FanDuel | 85-88 | -6.5% | -26.9 to +11.4% | +0.29 | -3.2% |

Chasing moves loses about the vig.

## Does the signal add anything beyond the market?

Slope per point of signal, with 95% ranges clustered by date, over every scored game:

| Question | Spread (435 games) | Totals (1,313 games) |
|---|--:|--:|
| Does it predict where the line goes? | +0.29 (+0.04 to +0.54) | +0.28 (+0.14 to +0.42) |
| Does it predict the result against the entry line? | +1.53 (-0.05 to +3.11) | +0.12 (-0.73 to +0.97) |
| Does it predict the result against the closing line? | +1.24 (-0.33 to +2.81) | -0.16 (-0.99 to +0.68) |

Both signals predict line movement. Only the spread signal hints at anything beyond the close, and its range still includes zero.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | All tables. |
| **Previously reported, not rerun** | None. |
| **Statistical inference** | Draw shares, slopes and ranges. |
| **Exploratory** | None. |
| **Missing data** | Limits; quotes in collection gaps. |
| **Unresolved** | Whether the spread signal holds information the close lacks. |
