# Independent audit: summary

Data through December 20, 2026, with odds through 4:48 PM ET on December 21.

**Neither model has shown an edge that beats the price paid. Spread v1 carries real information and is worth tracking on paper. Totals v1 should not be bet.**

| Model | Verdict | Why |
|---|---|---|
| Spread v1 | Paper-trade | 62-43 at the first verified line (+12.7%), but the 95% range runs from -4.7% to +26.2%. Priced against the Pinnacle close, the same bets are worth -0.6% each. |
| Totals v1 | Do not bet; keep logging | 124-115 (-0.9%). Its signal says nothing about the final score once the closing line is known (slope -0.29). |

## Corrected live records

| Record | W-L | Win rate | 95% range | Units | Return | 95% range |
|---|--:|--:|--:|--:|--:|--:|
| Spread v1, original, first verified line | 62-43 | 59.0% | 49.5 to 68.0% | +13.34 | +12.7% | -4.7 to +26.2% |
| Spread v1, original, last line before tip | 57-48 | 54.3% | 44.8 to 63.5% | +3.54 | +3.4% | -13.0 to +16.2% |
| Spread v1, game day, first verified line | 48-36 | 57.1% | 46.5 to 67.2% | +7.38 | +8.8% | -13.8 to +22.5% |
| Spread v1, game day, last line before tip | 44-40 | 52.4% | 41.8 to 62.7% | -0.14 | -0.2% | -23.1 to +14.2% |
| Totals v1, original, first DraftKings line | 124-115 | 51.9% | 45.6 to 58.1% | -2.04 | -0.9% | -12.5 to +11.4% |
| Totals v1, original, DraftKings close | 120-121 | 49.8% | 43.5 to 56.1% | -12.30 | -5.1% | -16.8 to +6.8% |

The hub showed spread v1 at 62-42 and +14.34 units. One win was graded on a sign-flipped quote and becomes a loss. One winning bet had been left out because its game was never matched. The two changes give 62-43 and +13.34.

## Findings, most serious first

1. **Critical: the live results do not show a bettable edge yet.** Both models get better numbers than comparable bets, by +0.73 points for spreads and +0.49 for totals. After paying the vig, that is worth -0.6% per spread bet and -1.1% per totals bet if the close is right.
2. **Critical: the historical spread edge is weaker once choices are counted.** Letting each season pick its recipe from earlier seasons only gives 52.9% and +1.0% (95% range -1.9 to +3.8%), against +2.9% for the frozen recipe.
3. **Major: 2025-26 lost money, and nothing found here explains it away.** The model went 396-402. The November-December strength followed by a January collapse is not a yearly pattern: 4 of 7 earlier seasons leaned the same way, with an average gap of +0.1 points.
4. **Major: 15 of 33 days ran on ratings three or more days old, and 2 days had no run.** The latest run used stale ratings too.
5. **Major: odds are not collected overnight or from about 7:20 to 11:50 AM ET.** That blocks any test of betting in the morning.
6. **Minor: other bad quotes and dropped bets.** Three Pinnacle first-half totals were stored as full-game totals. The hub also dropped 25 graded FanDuel totals bets as their quotes aged out.

## What held up

- Both frozen models are unchanged, byte for byte.
- The published backtest reproduces exactly: 3,621-3,068-54.
- No sign that inputs include the game being predicted or later games. Using only earlier seasons for every constant changes the win rate by 0.02 points.
- Returning minutes, the one input that used later information, is not driving the result: 53.8% without it.

## What would change the verdicts

- **Spread v1 to betting:** price-adjusted value against the Pinnacle close with its whole 95% range above zero at the 1,000-bet checkpoint or a later one. That is a little over one season.
- **Spread v1 to dropped:** the top of that value's 95% range falls below zero at the 500-bet checkpoint or a later one.
- **Win-loss record alone cannot settle it.** If the true rate is 54%, proving it takes about 9,353 bets, or roughly 12 seasons.

The full rules are in `PROSPECTIVE_VALIDATION_PROTOCOL.md`.

## What each claim rests on

| Basis | Claims |
|---|---|
| **Independently verified** | Live records, quote checks, backtests A to C, leakage reruns, closing-value and control results. |
| **Previously reported, not rerun** | Opener results for 2018-19 to 2020-21; the earlier audit's counts that include 2014-15. |
| **Statistical inference** | All ranges, p-values and value after price. |
| **Exploratory** | Season-phase, team and conference cuts. |
| **Missing data** | Sportsbook limits, accepted bets, FanDuel quotes before December 9, raw SBR files. |
| **Unresolved** | Whether the 2025-26 decline is lasting. |
