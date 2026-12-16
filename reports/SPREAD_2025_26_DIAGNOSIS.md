# Why 2025–26 lost: a diagnosis

The published backtest won 54.9% over seven seasons and 49.3% in 2025–26. This report asks why, on the corrected data and corrected walk-forward (variant C, signal of 1.0+). It is a diagnosis only: nothing here selects, changes or tunes a model, and the subgroup cuts below must not be used to build rules.

Corrected baseline: prior seven seasons **2,552–2,103–42, 54.8%, +4.6%**; 2025–26 **393–405–5, 49.2%, -5.9%**. The decline to explain is **5.6 points**.

## Ranked explanations

| Rank | Explanation | Evidence | Share of the 5.6-point decline |
|---|---|---|---|
| 1 | **The earlier seasons overstated the true edge and 2025–26 was also unlucky.** | Pooled over eight seasons the rate is 54.0%. From that level, the chance that the worst of eight seasons is as low as 49.2% is 0.08; season-to-season differences are not statistically distinguishable (p = 0.13). After allowing for nine combinations the whole backtest is borderline (p ≈ 0.06). | Not separable from the rows below; plausibly most of it |
| 2 | **The market priced this information by the close, more than before.** | The closing line moved toward the model's side by 0.67 points in 2025–26 (65% of leans) against 0.47 in 2018–21. Where it moved a full point toward the model, the model went 165–185. Signal slope against the close fell to 0.35 ± 0.22 from 0.88 ± 0.09. | Unquantified; consistent with most of the within-group loss |
| 3 | **Favourites had a poor year against the spread and the model backs favourites 71% of the time.** | Market-wide, favourites covered 48.1% (47.2% from January), the lowest of eight seasons; the prior average was about 50%. | About 0.9 points |
| 4 | **The matchup interaction terms pointed the wrong way.** | Their combined slope was −2.0 ± 0.7 in 2025–26 after being positive in six of seven earlier seasons. Without them the same share of games goes 383–365 (51.2%) instead of 393–405 (49.2%). | About 1 to 2 points |
| 5 | **Overtime games.** | 9–33 in overtime, against a usual 41% (overtime compresses margins and hurts favourites). Overlaps with row 3. | About 1 point |
| 6 | Newly covered games | The recovered games went 21–36 at 1.0+. Without them 2025–26 is 372–369 (50.2%). These are valid games, so this is a correction, not an excuse. | 1.0 point of the level; none of the published decline |
| 7 | Matching errors | No reused record, removed game or changed line in 2025–26. | 0 |
| 8 | Bad closing lines in 2025–26 | Graded against each provider alone: 345–349–20 and 313–326. A half point in the model's favour on every game would still give 51.2%. | 0 |

Rows 3 to 5 overlap and together account for roughly 2 to 3 of the 5.6 points. **About half of the decline has no specific explanation** beyond rows 1 and 2, which cannot be told apart with one season.

## A. Data quality

- **Source and match quality.** All 5,699 eligible 2025–26 games are CBBD, 5,698 matched on exact date, both teams and score (tier A, high confidence). High-confidence-only therefore changes nothing.
- **Sanity of the lines.** The closing line's correlation with the final margin was 0.666 in 2025–26 (range 0.601 to 0.666 across seasons) and with Torvik's pre-game line 0.964. Mean absolute closing error 8.96 points against 8.68 to 9.04. Nothing unusual.
- **Half-point sensitivity.** Moving every line half a point against the model: 2025–26 — (46.9%), prior seasons 53.1%. Half a point in favour: — (51.2%), prior 56.7%. A half point is worth about 1.7 points of win rate in either direction, so execution matters as much as the model, but no plausible line error turns 2025–26 into a typical season.
- **Provider quirk.** Stored spreads for two providers are never whole numbers. In 2025–26 the close is the middle of two providers, so 43% of closes sit on a quarter point and cannot push. Leans where the providers agreed within half a point: 300–316; where they differed by a point or more: 46–46–5. Graded on each provider alone the season is still a loser.
- **Coverage.** 2025–26 gained 408 games from the corrected matching. See row 6 above.

## B. Signal quality

| Season | Games | Slope of result on signal | Correlation | MAE, close | MAE, close + signal | Share at 1.0+ | Avg cover margin at 1.0+ | Decided by 3 or fewer (W–L) | Decided by 10+ (W–L) | Overtime (W–L) |
|---|---|---|---|---|---|---|---|---|---|---|
| 2018–19 | 5,516 | 0.96 ± 0.22 | 0.060 | 8.772 | 8.759 | 15% | +1.39 | 98–84 | 173–122 | 15–31 |
| 2019–20 | 5,015 | 0.41 ± 0.22 | 0.026 | 8.753 | 8.767 | 15% | +0.89 | 93–86 | 135–116 | 15–27 |
| 2020–21 | 3,853 | 0.69 ± 0.30 | 0.037 | 9.042 | 9.031 | 10% | +0.67 | 44–38 | 80–69 | 7–7 |
| 2021–22 | 5,204 | 0.90 ± 0.25 | 0.050 | 8.681 | 8.671 | 10% | +1.58 | 62–52 | 112–83 | 12–18 |
| 2022–23 | 5,550 | 1.13 ± 0.25 | 0.062 | 8.851 | 8.833 | 10% | +1.17 | 54–61 | 128–102 | 19–15 |
| 2023–24 | 5,274 | 1.13 ± 0.23 | 0.068 | 8.861 | 8.832 | 14% | +1.47 | 77–68 | 158–109 | 24–24 |
| 2024–25 | 5,381 | 0.90 ± 0.21 | 0.058 | 8.759 | 8.746 | 16% | +1.75 | 96–101 | 174–118 | 15–31 |
| 2025–26 | 5,699 | 0.35 ± 0.22 | 0.021 | 8.958 | 8.974 | 14% | -0.01 | 91–68 | 149–155 | 9–33 |

A perfectly calibrated signal would have a slope of 1. Prior seasons pooled: 0.88 ± 0.09. In 2025–26 it was 0.35 ± 0.22 over all games and 0.03 ± 0.30 among qualifying games: the signal carried almost no information that season. Adding the signal to the close made the forecast slightly worse (MAE 8.974 against 8.958); 2019–20 is the only other season where that happened.

The loss was not a run of bad beats. Games decided by 3 points or fewer went 91–68 in the model's favour. The damage was in games decided by 10 or more (149–155; every earlier season was clearly positive there) and in overtime (9–33).

## C. Where it lost

In every cut below the mix of games barely changed; the loss is inside the groups.

### Month
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| Nov | 348–302–6 | 53.5% | 14% | 89–75 | 54.3% | 20% |
| Dec | 544–441–7 | 55.2% | 21% | 94–75 | 55.6% | 21% |
| Jan | 748–587–17 | 56.0% | 29% | 92–101–3 | 47.7% | 24% |
| Feb | 625–521–8 | 54.5% | 25% | 75–104–2 | 41.9% | 23% |
| Mar | 280–250–4 | 52.8% | 11% | 42–50 | 45.7% | 11% |
| Apr | 7–2 | 77.8% | 0% | 1–0 | 100.0% | 0% |

Mix effect -0.2 points; within-group effect -5.4 points.

November and December were normal (183–150). January to March was 209–255.

### Phase
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| non-conference | 814–679–12 | 54.5% | 32% | 163–132 | 55.3% | 37% |
| conference | 1,569–1,273–29 | 55.2% | 61% | 198–237–5 | 45.5% | 55% |
| tournaments | 169–151–1 | 52.8% | 7% | 32–36 | 47.1% | 8% |

Mix effect -0.1 points; within-group effect -5.5 points.

### Games each team had played
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| 0-4 | 259–220–7 | 54.1% | 10% | 54–48 | 52.9% | 13% |
| 5-9 | 474–373–5 | 56.0% | 18% | 76–64 | 54.3% | 17% |
| 10-19 | 915–725–18 | 55.8% | 35% | 127–119–3 | 51.6% | 31% |
| 20+ | 904–785–12 | 53.5% | 36% | 136–174–2 | 43.9% | 39% |

Mix effect -0.1 points; within-group effect -5.5 points.

The 20+ bucket was also the weakest before 2025–26.

### Venue and side
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| bet on home team | 1,143–941–22 | 54.8% | 45% | 174–171–4 | 50.4% | 43% |
| bet on road team | 1,115–931–18 | 54.5% | 44% | 168–171–1 | 49.6% | 42% |
| neutral | 294–231–2 | 56.0% | 11% | 51–63 | 44.7% | 14% |

Mix effect +0.0 points; within-group effect -5.6 points.

### Favourite or underdog
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| favourite | 1,777–1,457–29 | 54.9% | 69% | 275–295–4 | 48.2% | 71% |
| underdog | 759–624–13 | 54.9% | 30% | 117–107–1 | 52.2% | 28% |
| pick'em | 16–22 | 42.1% | 1% | 1–3 | 25.0% | 0% |

Mix effect +0.0 points; within-group effect -5.6 points.

### Size of the spread
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| 0-3 | 552–483–7 | 53.3% | 22% | 89–94 | 48.6% | 23% |
| 3.5-6.5 | 720–571–18 | 55.8% | 28% | 104–108–1 | 49.1% | 27% |
| 7-10 | 460–374–5 | 55.2% | 18% | 68–66–4 | 50.7% | 17% |
| 10.5-15 | 412–337–5 | 55.0% | 16% | 52–53 | 49.5% | 13% |
| 15.5+ | 408–338–7 | 54.7% | 16% | 80–84 | 48.8% | 20% |

Mix effect -0.0 points; within-group effect -5.5 points.

### Signal strength
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| 1.0-1.5 | 2,007–1,688–34 | 54.3% | 79% | 307–309–4 | 49.8% | 77% |
| 1.5+ | 545–415–8 | 56.8% | 21% | 86–96–1 | 47.3% | 23% |

Mix effect +0.1 points; within-group effect -5.6 points.

Stronger signals did worse in 2025–26, the reverse of every pooled result.

### Conference level
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| both power | 416–351–10 | 54.2% | 17% | 75–74 | 50.3% | 19% |
| neither power | 1,880–1,519–28 | 55.3% | 73% | 265–282–5 | 48.4% | 69% |
| one power | 256–233–4 | 52.4% | 10% | 53–49 | 52.0% | 13% |

Mix effect -0.1 points; within-group effect -5.5 points.

### Coaching change
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| a new coach | 819–664–10 | 55.2% | 32% | 128–160–2 | 44.4% | 36% |
| no new coach | 1,733–1,439–32 | 54.6% | 68% | 265–245–3 | 52.0% | 64% |

Mix effect +0.0 points; within-group effect -5.6 points.

### Returning minutes of the backed team
| | Prior seven seasons | Win rate | Share of leans | 2025–26 | Win rate | Share of leans |
|---|---|---|---|---|---|---|
| <30% | 365–267–3 | 57.8% | 14% | 230–227–4 | 50.3% | 57% |
| 30-50% | 766–673–12 | 53.2% | 31% | 127–152–1 | 45.5% | 35% |
| 50-70% | 912–808–19 | 53.0% | 37% | 36–26 | 58.1% | 8% |
| 70%+ | 509–355–8 | 58.9% | 19% | — | — | 0% |

Mix effect +1.0 points; within-group effect -6.6 points.

Average returning minutes across all games, by season: 2018–19 55% · 2019–20 54% · 2020–21 54% · 2021–22 58% · 2022–23 48% · 2023–24 45% · 2024–25 38% · 2025–26 27%. The fall to 27% in 2025–26 is steep. It may be real (transfers) or a gap in the roster source for that season; **this needs checking against the source and is unresolved**. The roster inputs carry almost no weight in the model (coefficients near zero), so they did not drive the signal directly, but a league where three-quarters of minutes are new is one where season-to-date team statistics mean something different.

**Caution on subgroups.** 35 cells were examined. 12 show a change of two standard errors or more against 1.8 expected by chance, but they are not independent tests: the whole season sits 5.6 points lower, so most large cells look "significant" for that reason alone. No cell did significantly better than its own history. This points to a broad failure, not a pocket.

## D. Individual factors

Coefficients are from the fold that predicts 2025–26 (trained on all earlier seasons). "Slope alone" is the result regressed on that one standardised input.

| Input | Coefficient | Slope alone, earlier seasons | Range across earlier seasons | Slope alone, 2025–26 | Same sign as coefficient? | Spread of input vs earlier (ratio) |
|---|---|---|---|---|---|---|
| o_3p_pct_diff | -0.32 | -0.24 ± 0.05 | -0.38 to -0.06 | -0.45 ± 0.16 | yes | 0.93 |
| o_3par_diff | +0.26 | +0.16 ± 0.05 | -0.08 to +0.46 | -0.06 ± 0.14 | **no** | 1.08 |
| o_orb_diff | +0.26 | +0.29 ± 0.05 | -0.08 to +0.56 | +0.19 ± 0.16 | yes | 0.96 |
| o_ast_diff | +0.21 | +0.19 ± 0.05 | +0.03 to +0.50 | +0.12 ± 0.15 | yes | 1.00 |
| d_orb_diff | -0.21 | -0.18 ± 0.05 | -0.35 to -0.04 | -0.30 ± 0.14 | yes | 1.06 |
| d_3p_pct_diff | +0.20 | +0.09 ± 0.05 | -0.19 to +0.31 | +0.09 ± 0.15 | yes | 0.97 |
| d_foul_diff | +0.18 | +0.15 ± 0.05 | -0.12 to +0.41 | -0.08 ± 0.15 | **no** | 0.97 |
| o_tov_diff | -0.15 | -0.07 ± 0.05 | -0.25 to +0.12 | -0.05 ± 0.16 | yes | 0.93 |
| tempo_diff | -0.14 | -0.17 ± 0.05 | -0.36 to -0.03 | -0.08 ± 0.16 | yes | 0.94 |
| x_3par | +0.13 | +0.13 ± 0.05 | -0.14 to +0.30 | -0.33 ± 0.11 | **no** | 1.33 |
| d_blk_diff | +0.13 | +0.18 ± 0.05 | -0.12 to +0.31 | -0.08 ± 0.16 | **no** | 0.97 |
| d_stl_diff | +0.12 | +0.22 ± 0.05 | -0.15 to +0.39 | -0.08 ± 0.14 | **no** | 1.06 |
| d_tov_diff | +0.11 | +0.23 ± 0.05 | -0.06 to +0.40 | +0.02 ± 0.15 | yes | 0.98 |
| x_tov | +0.09 | +0.07 ± 0.05 | -0.14 to +0.18 | +0.13 ± 0.13 | yes | 1.11 |
| new_coach_diff | -0.08 | -0.09 ± 0.05 | -0.52 to +0.16 | +0.05 ± 0.14 | **no** | 1.04 |
| d_ftr_diff | -0.07 | +0.12 ± 0.05 | -0.16 to +0.44 | -0.08 ± 0.15 | yes | 1.00 |
| d_3par_diff | -0.06 | -0.05 ± 0.05 | -0.26 to +0.26 | +0.08 ± 0.14 | **no** | 1.07 |
| x_orb | -0.06 | -0.09 ± 0.05 | -0.33 to +0.15 | +0.28 ± 0.13 | **no** | 1.14 |
| x_ftr | -0.02 | -0.01 ± 0.05 | -0.17 to +0.22 | +0.30 ± 0.14 | **no** | 1.05 |
| o_ft_pct_diff | -0.01 | -0.06 ± 0.05 | -0.32 to +0.24 | +0.06 ± 0.16 | **no** | 0.93 |
| o_2p_pct_diff | -0.01 | +0.04 ± 0.05 | -0.15 to +0.32 | -0.01 ± 0.14 | yes | 1.03 |
| o_ftr_diff | -0.01 | -0.03 ± 0.05 | -0.25 to +0.30 | -0.02 ± 0.14 | yes | 1.06 |
| ret_min_diff_x_early | -0.01 | +0.03 ± 0.05 | -0.28 to +0.31 | +0.03 ± 0.17 | **no** | 0.88 |
| ret_min_diff | +0.00 | +0.06 ± 0.05 | -0.18 to +0.29 | +0.27 ± 0.16 | yes | 0.92 |

- Every input's single-season slope has a standard error near 0.15, so one season cannot show that any individual factor "broke". Only **x_3par** (the three-point-rate matchup term) moved by more than two standard errors, and its spread across games was 33% wider than in training.
- Inputs with a meaningful coefficient whose 2025–26 slope had the opposite sign: o_3par_diff, d_stl_diff, d_blk_diff, d_foul_diff, x_3par.
- The inputs that held up: offensive three-point percentage, offensive and defensive rebounding, assists.

Combined slope of each family's contribution, by season (1 = as strong as the model assumes):

| Family | 2018–19 | 2019–20 | 2020–21 | 2021–22 | 2022–23 | 2023–24 | 2024–25 | 2025–26 |
|---|---|---|---|---|---|---|---|---|
| tempo | +0.9 | +2.5 | +1.0 | +0.9 | +0.5 | +0.2 | +1.2 | +0.5 |
| offence | +0.8 | +0.6 | +1.2 | +0.8 | +1.2 | +1.4 | +1.2 | +0.9 |
| defence | +2.1 | +0.3 | +0.2 | +1.6 | +1.8 | +2.1 | +0.8 | +0.4 |
| matchup | +0.9 | -0.3 | +0.6 | +1.5 | +0.5 | +0.9 | +0.7 | -2.0 |

(The roster family is omitted: its contribution is too small for a stable slope.)

Diagnostic walk-forwards with one family removed, holding the share of games constant so the comparison is fair. **These are diagnostics, not candidate models.**

| Removed | Prior seven seasons | Win rate | 2025–26 | Win rate |
|---|---|---|---|---|
| tempo | 2,551–2,084–46 | 55.0% | 402–411–6 | 49.4% |
| roster | 2,536–2,109–44 | 54.6% | 399–408–4 | 49.4% |
| offence | 2,452–2,190–43 | 52.8% | 391–422–2 | 48.1% |
| defence | 2,558–2,190–46 | 53.9% | 337–365–4 | 48.0% |
| matchup | 2,566–2,137–45 | 54.6% | 383–365–4 | 51.2% |
| nothing (full model) | 2,552–2,103–42 | 54.8% | 393–405–5 | 49.2% |

| Kept | Prior seven seasons | Win rate | 2025–26 | Win rate |
|---|---|---|---|---|
| tempo only | 2,466–2,387–57 | 50.8% | 301–288–1 | 51.1% |
| roster only | 2,163–2,287–48 | 48.6% | 484–514–4 | 48.5% |
| offence only | 2,452–2,188–39 | 52.8% | 416–402–3 | 50.9% |
| defence only | 2,466–2,191–46 | 53.0% | 398–396–3 | 50.1% |
| matchup only | 2,394–2,185–50 | 52.3% | 408–460–3 | 47.0% |

Offence and defence rates carry the result in earlier seasons. The matchup terms added about 0.2 points before and cost about 2 points in 2025–26. Roster inputs alone are below break-even in both periods. No family alone would have made 2025–26 profitable.

## E. How unusual was it?

- Against the prior seven seasons' rate (54.8%), 393 wins in 798 is 3.2 standard errors low (p = 0.0008). Date-level resampling gives a 2025–26 range of 46.1% to 52.5% and a decline of 2.0 to 9.1 points. Same-day results are not positively correlated (design effect 0.88).
- That comparison flatters the model, because the prior rate was the benchmark only after 2025–26 came in low. Asking instead whether eight seasons could come from one constant rate: the chance that the worst of eight is this bad is 0.08, and the test for any difference between seasons gives p = 0.13.
- So 2025–26 is **unusual if the true rate is 54.8%, and unremarkable if the true rate is nearer 52 to 53%**. The data cannot separate "the edge was always smaller than it looked" from "the edge faded".
- All nine combinations were worse in 2025–26 than before:

| Combination | Prior seven seasons | Win rate | 2025–26 | Win rate |
|---|---|---|---|---|
| A at 0.5+ | 4,201–4,083–116 | 50.7% | 538–567–5 | 48.7% |
| A at 1.0+ | 573–596–24 | 49.0% | 28–38 | 42.4% |
| A at 1.5+ | 73–81–3 | 47.4% | — | — |
| B at 0.5+ | 2,329–2,292–60 | 50.4% | 393–450–4 | 46.6% |
| B at 1.0+ | 272–260–7 | 51.1% | 20–22 | 47.6% |
| B at 1.5+ | 26–30–2 | 46.4% | 0–1 | 0.0% |
| C at 0.5+ | 8,186–7,269–151 | 53.0% | 1,235–1,236–8 | 50.0% |
| C at 1.0+ | 2,552–2,103–42 | 54.8% | 393–405–5 | 49.2% |
| C at 1.5+ | 545–415–8 | 56.8% | 86–96–1 | 47.3% |

## Limits

- One season. Every factor-level and subgroup statement has a wide error.
- No play-by-play, injuries or lineup data were used.
- Opening lines exist for 2025–26 and 2018–21 only, so the "market absorbed it" explanation rests on comparing those two periods.
- The returning-minutes series for 2025–26 has not been verified against its source.
- Changed files for this part: new `audit/diagnosis.py`. Nothing else.

## Reproduce

All commands run from the audit worktree (`/home/user/BB_audit`, local branch `audit/spread-v1`, started from commit `1aa9d70cf115ba8ce3d0eebf67512882c3c0cd8d`). They read existing local files only and make no network calls.

```
python3 audit/reproduce_original.py     # rerun the original builder and study, compare with stored and published numbers
python3 src/build_spreads_v2.py         # corrected matching -> private corrected table
python3 audit/match_audit.py            # original matcher traced, compared with corrected, by season
python3 audit/backtest.py               # nine combinations on original and corrected data, with the decomposition
python3 audit/strict.py                 # strict walk-forward (about 11 minutes)
python3 audit/alpha_multi.py            # alpha audit and best-of-nine uncertainty
python3 audit/diagnosis.py              # 2025-26 diagnosis
python3 audit/distance.py               # opening line against closing line
python3 audit/forward_replay.py         # replay the private quote archive through the shared selection and ledger
python3 audit/forward_distance.py       # forward leans graded at lines from different hours before tip
python3 audit/write_reports.py          # these reports
python3 -m pytest tests -q              # 73 passed, 1 expected failure (the test that documents the original defect)
python3 frozen/spread_v1/check.py && python3 frozen/v1/check.py
```

Game-level audit trails are in ignored private storage, `data/raw/audit/` (start manifest with file hashes, original and corrected tables, match and quarantine tables, every scored frame, result files, the replayed ledger). Nothing in this report is game-level.
