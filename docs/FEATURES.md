# Model input dictionary

The training command saves the exact requested column lists in each run's `run.json`. Columns are derived by `src/matches/Form_and_features.py`, `src/matches/Elo.py` and `src/players/valuation_data.py`. Prices for A, B and C are in millions of euros internally. The website stores whole euros. All forecast-day comparisons use a strict earlier-than cutoff for observations.

## Match outcomes

The forest receives 13 differences, always home minus away. Each name below has the prefix `diff_`. Both teams' rolling sequences exclude the match being predicted.

| Suffix | Source and calculation |
|---|---|
| `last5_points` | Football-Data league results. Mean of 3, 1 or 0 points over five games |
| `last5_goals_scored`, `last5_goals_conceded`, `last5_goal_diff` | Mean goals for, against and net per game over five |
| `last5_shots_on_target`, `last5_shots_on_target_conceded` | Mean shots on target for and against over five |
| `last5_venue_points`, `last5_venue_goals_scored`, `last5_venue_goals_conceded` | Same averages over the previous five at the corresponding venue |
| `last38_points`, `last38_goal_diff` | Mean points and goal difference in the previous 38 games |
| `days_rested` | Days since preceding league fixture, capped at 14. Missing prior date gives 14 |
| `elo` | Rating difference before kickoff. For future predictions use the most recent completed game |

Form resets after an absence from the league. Newly promoted sides use prior seasons' promoted-team means to fill short windows when available. Otherwise at least five games are required. The live fit keeps rows with complete features. The historical forest follows its existing earlier-season training rule, which can include early rows with missing features. Future matches use fixed current form with calendar-based rest. Undated fixtures use the day after the last recorded result. No odds, targets or post-match ratings enter the forest.

## A and B · shared features

| Inputs | Meaning |
|---|---|
| `pos`, `window` | Most frequent starting role from Sportmonks formation slots with a broad-position fallback. Forecast window is Autumn, Winter, Spring or Season end |
| `age`, `age_sq`, `young`, `older` | Years since birth divided using 365.25 days per year, squared distance to 25, years below 21 and above 29 truncated at zero |
| `share`, `start_share`, `minutes_k` | Minutes divided by 90 times observed club games, starts per club game, minutes in thousands |
| `rating` | Minutes-weighted Sportmonks rating over rated appearances |
| `elo`, `ppg` | Latest earlier club Elo and season points per game at the player's latest observed club |
| `experience` | Distinct earlier PL seasons observed, unknown in the first data season |

The latest match at the cutoff determines club. Current-season player totals can include multiple clubs. Inputs use London match days. Eligibility requires four club games, at least 450/3420 of possible minutes, and ages 15 through 45. This share rule differs from the 450 actual minutes required to display a value label.

## A · price movement

| Inputs | Meaning |
|---|---|
| `log_prior`, `days_since`, `momentum` | Log latest positive Transfermarkt price, days since it was published, log ratio to preceding observation. A prior older than 365 days is excluded |
| `share_change`, `rating_change` | Current minutes share minus previous full-season share and current rating minus previous weighted rating |
| `recent_share`, `start_change`, `form_rating` | Minutes share in the current club's last five games, recent minus season start share, mean available rating in those games |
| `delta_goals`, `delta_assists`, `delta_xg`, `delta_xa` | Current per-90 rate minus previous season's rate. Prior season requires full stat coverage |
| `injury_share` | Sportmonks injury absence rows through the previous day divided by observed club games |

## B · performance value

| Inputs | Meaning |
|---|---|
| `market_level` | Leave-one-out median of snapshot log prices. Excludes the player's own price |
| `captain_share`, `rating_sd` | Captain appearances per club game, sample rating deviation after at least five ratings |
| `previous_rating`, `previous_share` | Last season's minutes-weighted rating and minutes divided by 3,420 |
| Sportmonks rates | Append `90` to each of `goals`, `assists`, `shots_total`, `shots_on_target`, `key_passes`, `big_chances_created`, `successful_dribbles`, `tackles_won`, `interceptions`, `clearances`, `duels_won`, `aerials_won`, `ball_recoveries`, `saves`. Multiply totals by 90 and divide by minutes |
| FPL rates | `bonus90`, `clean_sheets90`, `xg90` and `xa90` divide by covered minutes only. Require coverage of at least half the player's minutes. Expected stats before 2022–23 are missing. Ambiguous player/day joins are excluded |
| Position percentiles | Prefix `pct_` to `rating`, `goals90`, `assists90`, `key_passes90`, `interceptions90`, `duels_won90` and `saves90`. Rank within the eligible position group on that day |

Ridge and CatBoost use training-fold means and standard deviations, drop near-constant columns, clip z-scores to ±6 and fill missing standardized values with zero. Missing flags appear for training columns with gaps except expected goals and assists and their changes. Categories use training-only one-hot columns. Each player-season has total weight one. B's raw fit excludes the player's price. Its subsequent correction uses known price bands and same-day market gaps. Players with at least 900 minutes and a prior price above €5m get a further correction from earlier seasons' errors, grouped by forecast window, minutes and price. C blends held-out predictions and the prior, with no additional raw features.

## D · experimental paid transfer fee

Inputs are log Transfermarkt value in euros at the move, the four age terms above, tenure in years when the previous destination matches the seller, and both clubs' latest earlier PL Elo. Categorical inputs are listed position, December–February versus other months and membership of each club in the PL mapping. D uses training-only standardisation, clipping, missing flags and one-hot categories. Free moves, missing fees and nonpositive values are excluded. Club membership and position come from the available reference mappings and may lack historical vintages. This is a retrospective conditional fee estimate, not a forecast that a player will transfer.
