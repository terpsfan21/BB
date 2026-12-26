# V6 research, December 26, 2026

Historical data only, zero stake. Three studies asked whether anything justifies a V6. **Nothing does.** No active model, threshold or registered rule was changed.

| Study | Question | Answer |
|---|---|---|
| [operational](operational/README.md) | Does V4 as it runs live match V4 as published? | Yes, apart from 42 of 9,012 one-point decisions. Average error 1.669 against 1.668 points |
| [operational](operational/README.md) | Does V3 and V4 agreeing beat V4 at the same number of picks? | No. 0.10 fewer points gained by the close (0.04 to 0.17). The higher paper return is V3's own |
| [movement](movement/README.md) | Do separate models for whether, which way and how far beat V4? | No. Best gain in error 0.007 points (-0.005 to 0.017), with no more points gained by the close |
| [movement](movement/README.md) | Can moves of 1, 2 or 3+ points be predicted? | Size a little, whether the line moves almost not. The probabilities ran too high in 2024 and too low in 2026 |
| [movement](movement/README.md) | Did the market change from 2024 to 2026? | Yes. The move per point of V3 signal rose from 0.84 to 1.93. No faster-learning version of V4 earned a place |
| [books](books/README.md) | How long does a new DraftKings line last? | Unchanged after 2 minutes 97%, 10 minutes 90%, 1 hour 64%, 2 hours 49% |
| [books](books/README.md) | Do other books or the opening price add something? | Not proven. Peer openers without clock times leak later moves; the price already charges for its own signal |

## What this suggests, for a decision after April 15, 2027

1. Show V4 and V3 at V5's weekly number of picks beside V5. Otherwise its result cannot be told apart from being more selective.
2. Test once whether the gap to books already open adds to V4, using this season's recorded clock times.
3. Keep acting on first lines quickly, but seconds do not matter: about 95% keep the same number and price for two minutes.

## Limits

Every season used here had been studied before, so none of this is an untouched test. DraftKings has two seasons, 2024 and 2026, and the opener-speed
figures cover 14 days in December 2026, before the blind window. The registered evaluation of V3, V4 and V5 stays the first clean test.

Main results were recomputed with separate code and agree. The movement study weights the two seasons by games; pooling the picks instead makes its
losses in points gained smaller (-0.03 to -0.05 rather than -0.05 to -0.07) and changes no conclusion.
