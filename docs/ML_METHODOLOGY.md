# Reproduce FotGenie models

This workflow recreates fitted predictions, season scoreboards and evaluation reports. It does not download live feeds during training. Model objects are fitted in memory. All run artifacts and source dumps stay under the ignored `training/` directory.

## First run

Use a trusted training bundle and a local PostgreSQL 18 server. The owner must provide the data separately, subject to provider permissions. The 23-table website snapshot lacks raw FPL inputs and is insufficient for fitting. An empty local PostgreSQL installation is enough for replay. Its local account must be able to create databases and connect to `postgres`. Install `pg_dump` and `pg_restore` on PATH or use the standard Windows PostgreSQL 18 location. Use Python 3.11 x64 and run from the project root.

1. Put the six supplied files under `training/baseline/`. Keep their original names and bytes. Use the matching `Data/Mappings/PL/teams.csv` from this checkout.
2. Set `PGHOST=localhost`, `PGPORT`, `PGUSER`, `PGPASSWORD` and `PGDATABASE` in a private `.env`. Use `PGDATABASE=postgres` for an empty installation. Provider credentials are unnecessary. Never restore a dump from an untrusted source.
3. Install the tested dependencies and train in PowerShell.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-lock.txt
.venv\Scripts\python -m pip check
.venv\Scripts\python -m scripts.train --all
```

Use `--matches`, `--valuations` or `--fees` instead of `--all` to run a single family. Add `--evaluate-only` to keep metrics without a publishable bundle. This still refits models and runs checks. `--snapshot PATH` selects a different freeze. Do not use Python's `-O` flag. A training run creates a randomly named local database, checks input counts, rebuilds features, and drops only that temporary database on normal completion or a handled error. An abrupt process termination can leave an `ml_replay_*` database behind.

## Create a new freeze

Only maintainers with a complete development database need this step. The source must have the model output tables and saved runs, as well as every input below. Point `PGDATABASE` at that populated database. Use a new directory on each export.

```powershell
.venv\Scripts\python -m scripts.snapshot training --download-warmup --output training/new-freeze
.venv\Scripts\python -m scripts.train --all --snapshot training/new-freeze
```

The download flag fetches ten seasons of openfootball results using the existing Elo reader. Without the flag, supply a previously captured `training/warmup.csv` containing the mapped 3,800 games. The export uses one repeatable-read PostgreSQL snapshot shared with `pg_dump`. The manifest records counts, source-specific date coverage, capture time and SHA-256 checksums.

| File | Role |
|---|---|
| `inputs.dump` | Eleven input tables only. Results and schedule, players, Sportmonks matches/fixtures/absences, FPL registrations and gameweeks, Transfermarkt players/valuations/transfers |
| `warmup.csv` | 2010–11 through 2019–20 English league results for Elo |
| `teams.csv` | Club map checked against the checkout before use |
| `reference.json.gz` | Saved output rows for comparison and prior pre-kickoff forecasts for live scoring only |
| `elo-check.json.gz` | Pre-match Elo reference for each match ID, used only for verification |
| `manifest.json` | Version, checksums, row counts and observed ranges |

The replay checks all three boundaries separately. A checksum catches different input bytes, Elo verification catches a different warm-up or formula, and output comparison detects changes in forecasts. The manifest identifies one particular archive. Two exports of the same rows can have different archive hashes. Compare runs from the **same** freeze.

## Model decisions

- **Match forest.** The 500-tree classifier uses depth 5, minimum leaf size 5, square-root feature sampling and seed 0. Class order is H, D, A. Elo begins at 1,500 with K = 15, home bonus 60 and a one-third summer pull toward 1,500. Goal margin scales updates by `1 + log(1 + abs(goal difference))`. Promoted clubs inherit the pulled relegated-team average. The preseason table sums the expected points of all 380 fixtures using prior form and opening ratings. Live predictions are graded separately using the last saved forecast before kickoff.
- **A, price change.** Fit Ridge and CatBoost to the log ratio of next price to last price. Multiply the previous price by the exponentiated prediction.
- **B, performance value.** Regress log next price on football and market context. Ridge supplies the live estimate. Correct its scale by the median same-day log price gap among eligible peers in the same prior-price band, falling back to the day-wide median. For players with at least 900 minutes and a prior price above €5m, also apply the shrunken historical correction described in [playing-time calibration](EVALUATION.md#playing-time-calibration-3c1). C uses B Ridge before both corrections. CatBoost B is an evaluation comparator. Unpriced players may receive B without a next-price forecast.
- **C, next valuation.** Blend last price, A Ridge, A CatBoost and uncorrected B Ridge on the euro scale. Enumerate nonnegative weights in 5% steps summing to one. Select the first minimum mean absolute error on earlier eligible held-out outcomes. The first calibration fold starts with the prior alone.
- **D, experimental fee.** Fit Ridge on log paid-fee/value ratios using dated moves since 2017–18. Multiply the exponentiated ratio by the move-date valuation. Select alpha using the preceding season's median absolute percentage miss. Compare against unadjusted value and an age-band median ratio. D never writes website forecasts.

## Time boundaries and limitations

Valuation dates are 25 September, 1 December, 1 March and 20 May. Features use strictly earlier observations. The target is the first valuation on or after the forecast date and less than 200 days later. An unpublished outcome remains missing. Live valuation inputs close the day after the latest recorded match or price. Historical fit rows precede the validation season, validation precedes the test season, and training and validation labels must be published before the test cutoff. The live fit uses eligible labels known by its own cutoff.

Ridge searches 1, 10, 30, 100, 300, 1,000 and 3,000. CatBoost searches depths 4, 6 and 8 with 600 iterations, learning rate 0.05, L2 penalty 5, seed 42 and four threads. A and B tune by euro MAE. The fee grid ends at 1,000. Hybrid intervals use previous-season absolute log errors for 80% nominal coverage, falling back from window and age group to window and then all rows when groups have fewer than 30 observations. Label release requires every completed test season to pass the existing balance, coverage and bias checks. A partial season is reported separately.

These tests check date logic against today's frozen source records. Corrections, player mappings, FPL availability, historic positions, fixture rescheduling and provider reporting delays cannot be reconstructed fully from event dates. Historical club display metadata uses the export's most recent club. It is excluded from the predictor matrix. The market-change model and the fee experiment answer different questions. None of these scores measures whether a transfer will happen.

## Audit a run

`training/runs/<UTC timestamp>/run.json` records the revision when available, working source hashes including uncommitted edits, environment, snapshot identifier, hyperparameters, feature lists, tuning choices, weights and timestamps. `evaluation.json` contains the held-out metrics and reference differences. Only a standard run saves `outputs.json.gz`. A run without a completed evaluation is incomplete. See [feature definitions](FEATURES.md) and [evaluation](EVALUATION.md).

```powershell
.venv\Scripts\python -m scripts.train --compare training/runs/FIRST training/runs/SECOND
.venv\Scripts\python -m pytest -q tests/test_match_leaks.py tests/test_reproducibility.py tests/test_refresh.py
```

For all tests, configure a populated local development database and run `python -m pytest -q tests`. Use `python -m scripts.snapshot verify` for the separate 16-route website comparison. The API tests use a read-only in-process client.

## Publish only after review

`python -m scripts.publish training/runs/RUN` validates a run against its original local development database without writing to the target. It checks the bundle, input fingerprints, prior published states and kickoff times. To rehearse writing and rollback on a matching temporary website copy use `python -m tests.check_training training/runs/RUN`. Both commands accept `--snapshot PATH`. A frozen historical replay can still train after kickoff, but is no longer publishable as a live forecast.

Only the explicit `--apply` flag on `scripts.publish` commits reviewed outputs to the configured existing local database. This appends predictions and valuation metrics and replaces the two derived match scoreboards in a single transaction. It never uploads a snapshot. Existing direct loader scripts retain their original write behavior. Use the isolated runner for experiments.
