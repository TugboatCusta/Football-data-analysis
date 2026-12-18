# Evaluation

## Seasonal valuation review

### Playing-time calibration (3C.1)

The performance estimate now uses an additional correction for players with at least 900 minutes and a prior price above €5m. Each comparison group shares a forecast window, playing-time band (900–1,499, 1,500–2,499 or 2,500+ minutes) and prior price band (up to €15m, up to €40m or higher). The correction multiplies the estimate by `exp(median(log(actual / peer_estimate)) × n / (n + 50))`, where `n` counts earlier observations published before the season's first forecast. The ensemble still uses the unadjusted Ridge estimate.

| Measure | Previous | 3C.1 |
|---|---:|---:|
| Performance MAE, 4,491 completed-season player-dates | €9.106m | €8.906m |
| Direction correct, 2023/24–2025/26 | 456/663 (68.78%) | 446/651 (68.51%) |
| December bias for regulars, mean of absolute seasonal medians | 16.15% | 12.02% |
| 2026/27 undervalued share through 18 December | 38/55 (69.1%) | 30/51 (58.8%) |
| 2026/27 performance range coverage | 86.1% | 87.5% |

All three completed seasons passed the existing checks. The partial season also passed, with 41 of 51 labels correct across 46 players. That small sample remains provisional. The same seasons informed the choice of correction, so future updates are needed for independent validation.

## Historical review before calibration

**19 December 2026 · Previous model.** Across the September and December forecasts, 38 of 55 labels were undervalued (69.1%). The completed seasons all passed, so the existing release rule kept labels enabled.

This review uses the local run saved on 18 December at 16:31 UTC with 49,997 price records. Its information cutoff was the start of 19 December. The older frozen benchmark below uses a different dataset. These results describe the saved run and can change with new prices.

### How unusual is the imbalance?

The review counts forecast dates with at least 450 minutes and a known prior price. It scores the first published valuation within 200 days, excluding prices published on or after the reporting cutoff. The 296 resolved player-dates represent 242 players. The 55 classifications cover 52 players. The other 241 observations had prices inside their performance ranges.

| Check | Observed | Existing target | Current-season signal |
|---|---:|---:|---|
| Undervalued share of labels | 69.1% | 40–60% | Warning |
| Subsequent prices inside performance ranges | 86.1% | At least 75% | Pass |
| Largest absolute median error across prior price bands | 6.1% | At most 15% | Pass |

The player-level 95% bootstrap interval for the undervalued share is **56.1–80.4%**. It overlaps the upper end of the target. The point estimate still fails the check.

| Season | September and December labels resolved by 18 December | Undervalued share | Completed season |
|---|---:|---:|---:|
| 2023/24 | 6, September only | Excluded | 44.6% |
| 2024/25 | 66 | 69.7% | 51.2% |
| 2025/26 | 80 | 63.8% | 46.7% |
| 2026/27 | 55 | 69.1% | In progress |

December 2023 outcomes arrived on 19 December. Including those later results would give 58.0% that season and a three-season average of 63.8%. At the actual cutoff only two previous winters had December outcomes. Their equally weighted average was **66.7%**, 2.4 percentage points below this season. Two observations are too few to set a seasonal threshold.

### Do prices move in the expected direction?

An unchanged price counts as a miss. Overall 44 of 55 classifications were correct (80.0%, player-level 95% interval 69.1–89.7%).

| Signal | Correct | 95% interval | All eligible players moving that way | Matched labels | Correct among matched | Neutral peers | Difference |
|---|---:|---:|---:|---:|---:|---:|---:|
| Undervalued, then rose | 32/38 (84.2%) | 71.0–94.9% | 41.9% | 32/38 | 84.4% | 44.1% | +40.3 pp |
| Overvalued, then fell | 12/17 (70.6%) | 47.1–88.2% | 29.1% | 16/17 | 68.8% | 52.9% | +15.8 pp |

Each label gets up to five neutral peers from the same forecast date and position group, within four years of age and a factor of two in price and minutes. Rank by the sum of absolute age difference divided by four and absolute base-two log ratios for price and minutes. Break ties by player ID. Average the peer outcomes per label, then average those means equally. Exclude unmatched labels only from the paired comparison. Peers can recur. These differences are descriptive, with no causal interpretation. Intervals cover the raw rates only.

### What stands out in December?

The 1 December forecast contributed 35 undervalued and 15 overvalued labels. September contributed three and two. Playing time shows the most persistent split.

| December forecast | Undervalued / all labels at 450–899 minutes | Undervalued / all labels at 900+ minutes |
|---|---:|---:|
| 2023/24 | 7/20 | 11/14 |
| 2024/25 | 14/31 | 21/24 |
| 2025/26 | 13/33 | 27/32 |
| 2026/27 | 14/29 | 21/21 |

The first three rows include all subsequently resolved December forecasts. In those seasons the 900+ group had 59 undervalued labels out of 70 in December, versus 73 of 174 at the May checkpoint. The group changes as players accumulate minutes, so the comparison cannot isolate a calendar effect.

This December 19 of the 21 high-minute picks rose in price. Of the 16 with comparable high-minute peers, 15 rose (93.8%) versus 42.5% for peers. Yet across all 101 high-minute players the performance estimate exceeded the next price by a median 15.3%. A useful signal about direction can coexist with estimates that run high.

Other December observations overlap. Wingers and attacking midfielders accounted for 15 undervalued labels out of 16, and players priced above €15m through €40m accounted for 21 of 27. Recent prices (up to 90 days old at forecast) accounted for 24 of 29, compared with 10 of 19 for prices older than 180 days. Promoted clubs had only seven labels. The 10 labels associated with a recorded recent move split evenly. Treat these small groups as leads for further checks.

**Recommendation for review.** Keep the thresholds. Recheck the same groups at the March checkpoint before considering a calibration experiment. The overvalued sample is especially small. The live board has 23 undervalued and 11 overvalued players. All 276 priced players with 450+ minutes have prices at most 180 days old. These live picks have no role in the backtest.

## Evaluate the latest saved run

From the repository root, run the following against a local development database containing the valuation history and source tables.

```powershell
.venv\Scripts\python.exe -m src.pipeline.evaluate
```

The command uses a read-only PostgreSQL transaction and writes CSVs to `Data/Reports/valuation/`. Use `--output` to choose another directory. It does not fit or publish models. The frozen training replay remains separate.

- `checkpoints.csv` gives cumulative results for 25 September, 1 December, 1 March and 20 May. Cutoffs are exclusive at the next checkpoint, 1 August or the run date, whichever comes first. `earlier_seasons.csv` replays previous seasons at the same calendar cutoff. A reference needs a resolved observation in the checkpoint being compared.
- `direction.csv` and `peer_matches.csv` show sample sizes, matched outcomes and peer IDs. The status uses classification counts, with fewer than 30 insufficient, 30–99 provisional and 100+ established. These are descriptive conventions. They do not establish statistical power or control release. The 3C.1 run has 30 undervalued labels (provisional) and 21 overvalued labels (insufficient).
- `windows.csv` separates forecast dates and splits December by age, position, prior price, minutes, promotion, recent moves and price age. `minutes.csv` compares playing-time groups across windows. Both use outcomes resolved by the run date. Historical clubs come from the last league appearance before the forecast. Recent moves use dated club changes recorded in the prior 180 days. Missing transfer records can undercount moves. A reconstructed prior with a different price gets an unknown age.
- `release.csv` records the model's existing checks. `run.csv` identifies the model run, live counts and price freshness.

The 95% percentile intervals use 5,000 bootstrap samples with seed 1701, resampling players with all their observations. Intervals are omitted for constant outcomes or fewer than two players. Shared market updates, incomplete outcomes, historical source corrections and the small number of seasons limit inference. Only saved, resolved backtest rows are available. A missing future price is never counted as a miss.

## Frozen evaluation · 18 December 2026

Two full runs used the same frozen PostgreSQL data. One used the existing Python environment and one used a fresh installation of `requirements-lock.txt`. Inputs include 2,430 completed fixtures through 14 December, 48,092 valuations through 17 December and FPL gameweeks through 8 November. No provider refresh was performed. See [replay steps](ML_METHODOLOGY.md) and [features](FEATURES.md).

## Match predictions

The expanding-season backtest fits on earlier seasons. Each fixture uses its own pre-match information. The separate preseason standings exercise freezes team strength before a season. There were no completed live calls in the saved scoring table. The following results are retrospective.

| Season | Games | Forest accuracy | Forest log loss | Brier | Prior log loss | Bookmaker log loss |
|---|---:|---:|---:|---:|---:|---:|
| 2023–24 | 380 | 56.3% | 0.944 | 0.557 | 1.055 | 0.909 |
| 2024–25 | 380 | 53.7% | 0.981 | 0.584 | 1.080 | 0.971 |
| 2025–26 | 380 | 47.6% | 1.031 | 0.621 | 1.086 | 1.019 |
| 2026–27 partial | 150 | 46.0% | 1.052 | 0.632 | 1.095 | 1.041 |

On 1,140 completed-season games the forest achieved **52.5% accuracy** against 43.2% for pooled historical outcome frequencies and 54.2% for margin-adjusted bookmaker probabilities. The forest beat the historical baseline on log loss each season. Bookmakers remained stronger each season.

Log loss averages the negative natural log probability of the observed class. The multiclass Brier score sums squared errors over the three classes and averages games. Lower is better for both. Evaluation normalizes stored four-decimal probabilities, so scores can differ slightly from unrounded console results. Calibration in `evaluation.json` groups predicted winner confidence into ten equal bins and records accuracy and sample size. Each benchmark uses its available rows.

## Next Transfermarkt valuation

| Season | Player-dates | Last price MAE | Hybrid MAE | Hybrid RMSE | Median absolute % error | 80% interval coverage | Direction |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023–24 | 1,519 | €2.408m | €2.337m | €3.719m | 8.72% | 89.2% | 46.4% |
| 2024–25 | 1,463 | €2.857m | €2.219m | €3.622m | 7.14% | 86.7% | 59.8% |
| 2025–26 | 1,509 | €3.484m | €2.672m | €4.196m | 7.79% | 78.5% | 66.2% |
| 2026–27 partial | 511 | €4.116m | €3.109m | €4.664m | 7.69% | 82.4% | 65.6% |

Across 4,491 completed-season observations the hybrid reduced mean absolute error from €2.916m to €2.411m, **17.3% lower**. It improved MAE but had higher median percentage error than the prior in 2023–24. Direction counts up, unchanged and down separately. Unresolved future valuations are excluded. The partial season may overrepresent players repriced quickly. Repeated dates for a player are correlated.

The new run produced 365 performance estimates and 300 next-price forecasts. The 2026–27 weights are 10% prior, 40% A Ridge, 45% A CatBoost and 5% B Ridge. Performance-label checks passed in all completed evaluation seasons. The partial season failed the balance check with 29 above and 12 below out of 41 labels. Under the existing completed-season rule, labels remain enabled. Monitor that imbalance.

Valuation metrics include slices by season, position, age, realized price band and minutes. The realized price band is an evaluation slice only. Small groups are exploratory. B is a football-based estimate calibrated to peers. Its next-price error cannot establish an unobserved fair price.

## Experimental transfer fees

| Season | Eligible moves | Prior MAE | D MAE | D median absolute % error | D coverage |
|---|---:|---:|---:|---:|---:|
| 2023–24 | 301 | €5.29m | €5.06m | 32.56% | 83.39% |
| 2024–25 | 310 | €5.23m | €4.96m | 34.79% | 82.58% |
| 2025–26 | 314 | €5.52m | €5.66m | 34.26% | 77.71% |

Keep D experimental. It improved on market value alone in two seasons but missed by more in 2025–26. Undisclosed and free moves are outside this evaluation. The age-ratio benchmark and selected penalties are in `run.json`.

## Reproduction checks

To reproduce the **previous** valuation run using the December freeze, run the following diagnostic. It hides just the two later imports behind a view in a disposable database. It has no publication path.

```powershell
python -m tests.check_reference --exclude-price 521964 2026-10-07 --exclude-price 521964 2026-12-17
```

The controlled replay matched 5,365 saved valuation rows and all 16 metric records. This isolates the change to the data available when fitting the models. The ordinary training command always uses the full freeze.

The two full replays matched across 230 fixture forecasts, 1,290 scored games, 80 preseason team rows, 5,367 valuation outputs, 16 valuation metric rows, 5,002 blend member rows and 925 fee observations. Comparisons use natural keys for website tables, compare nested explanations and ignore generation timestamps. Numerical tolerances are 1e-8 absolute and 1e-10 relative. Elo must match to 1e-8 points.

All three match output tables matched the previous saved run. The updated freeze adds outcomes for Malick Thiaw's 25 September and 1 December forecasts and changes his live prior from €45m to €50m. All 5,000 previously scored next-price estimates were unchanged. The new peer correction changed 52 historical performance estimates. Live refitting changed all 300 current next-price forecasts by a median absolute €143,268. The largest change was €3,542,629. No live predictions were replaced.
