# FotGenie

**Premier League analytics, match predictions and player valuations**

![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=flat&logo=react&logoColor=61DAFB)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat&logo=docker&logoColor=white)
![Scikit-learn](https://img.shields.io/badge/Scikit--learn-F7931E?style=flat&logo=scikitlearn&logoColor=white)
[![Deployed on Vercel](https://img.shields.io/badge/Vercel-000000?style=flat&logo=vercel&logoColor=white)](https://fotgenie.vercel.app/)

FotGenie is a data science and machine learning project exploring how well historical Premier League data can predict match outcomes and estimate player market values.

**[Explore FotGenie ↗](https://fotgenie.vercel.app/)** · [Key Features](#key-features) · [Model Performance](#model-performance-and-evaluation) · [Getting Started](#getting-started)

## About the project

I combined match results, player statistics and historical valuations from several sources. Before training the models, I had to match players across datasets and work out which information would have been available at the time of each prediction.

**How much can we predict before kick-off?**

A team might have won its last five matches, but who did it play and where? The match model combines recent form, team strength ratings and home advantage to estimate the chances of a home win, a draw or an away win.

**What can a player’s performances tell us about their market value?**

I wanted to see how much we could learn from a player’s age, position, playing time and performances on the pitch. FotGenie compares an estimate based on those factors with one that also takes previous market valuations into account.

I tested the models on later seasons to see how well they performed on new data. For player valuations, one test was whether the model could improve on simply using each player’s last known market value.

I built a web app to make the results easier to explore. You can check past forecasts against match results and compare a player’s estimated value with their market value history.

## Key Features

### Match outcome prediction

The model uses recent form, Elo ratings and home advantage to estimate the chances of a home win, a draw or an away win.

![Brentford versus Newcastle match forecast, recent results and players to watch](docs/images/match-preview.png)

### Player market valuation

Compare a player’s performance-based valuation with the forecast for their next Transfermarkt update and see which factors shaped the valuation.

<p align="center">
  <img src="docs/images/market-value.png" width="46%" alt="Market value history for an undervalued player priced at €45m, with an €86m performance value and a €49m likely next price">
  <img src="docs/images/valuation-breakdown.png" width="46%" alt="Factors that contributed to the €86m performance value">
</p>

### Player analytics

Explore a player’s season totals and per-90 statistics, then see how they rank against others in the same position.

![Bruno Guimarães’s season totals and shooting percentiles compared with other central midfielders](docs/images/player-profile.png)

### Team analytics

Track a club’s league position, recent form, squad and transfer activity throughout the season.

![Liverpool’s league position, recent results, upcoming fixture and in-form players](docs/images/team-overview.png)

### Prediction tracking and evaluation

Check match forecasts against results and compare predicted league positions with the final standings.

![Comparison of predicted and final Premier League positions for the 2025–26 season](docs/images/prediction-tracking.png)

### Match heatmaps

See where each team and player was involved in a match, along with the share of actions in each third of the pitch. Heatmaps appear in the Stats tab of a match report, for a whole team or a single player.

## Data Sources and Collection

I combined match results, player performances and market valuations from five sources to study Premier League teams and players over time.

### Data Sources

| Source | Data collected | Collection method |
| --- | --- | --- |
| [Football-Data.co.uk](https://www.football-data.co.uk/) | Match results, match statistics and betting odds | CSV downloads |
| [Sportmonks](https://www.sportmonks.com/) | Fixtures, player and team statistics, match events, injuries, contracts and transfers | REST API |
| [Transfermarkt](https://www.transfermarkt.com/) | Player profiles, historical market valuations and transfer records | Kaggle dataset and web scraping |
| [Fantasy Premier League](https://fantasy.premierleague.com/) | Player statistics, fantasy points, fixtures and gameweek data | REST API and historical CSV files |
| [OpenFootball](https://github.com/openfootball/football.json) | Earlier match results used to initialise team strength ratings (Elo) | JSON downloads |

Match heatmaps use event positions from [pannadata](https://github.com/peteowen1/pannadata), an open repository of Opta match events that doesn’t state a licence. [SportsAPI Pro](https://sportsapipro.com/) is an optional backup for the current season. This repository contains the import scripts but none of the event data.

### Data Collection

I used Python to import historical player data from the [Transfermarkt dataset on Kaggle](https://www.kaggle.com/datasets/davidcariboo/player-scores) and the [Fantasy Premier League archive](https://github.com/vaastav/Fantasy-Premier-League). The collection scripts use APIs for recent fixtures and statistics, and web scraping to fill gaps in Transfermarkt’s valuation history after the Kaggle data ends.

The scripts store the data in PostgreSQL and cache selected API responses locally so I can rerun processing without downloading the same records again.

### Dataset Coverage

The figures below reflect the local database on 22 December 2026.

| Category | Coverage |
| --- | ---: |
| Primary competition | English Premier League |
| Match data | 2020/21 to 2026/27 (in progress) |
| Earlier seasons used to initialise Elo ratings | 2010/11 to 2019/20 |
| Matches | 2,440 |
| Players | 2,109 |
| Historical market valuations | 49,997 |
| Transfermarkt transfer records | 16,592 |
| Sportmonks transfer records | 415 |

The two transfer sources can cover the same move, so their record counts are reported separately.

## Data Cleaning and Feature Engineering

Each provider uses its own identifiers and naming conventions. Before training the models, I needed to link records for the same players and clubs, then turn their match histories into statistics I could calculate before each prediction.

### Data Cleaning and Integration

| Challenge | How I handled it |
| --- | --- |
| Inconsistent player names | Created a copy of each name for comparison, standardising accents, punctuation and capitalisation while keeping the original spelling for display. |
| Different player identifiers | Compared names, dates of birth, playing positions and whether players appeared for the same club in the same season. |
| Ambiguous matches | Flagged uncertain links for review and gave manual corrections priority over automatic matches. |
| Different club names | Mapped each provider’s club names to a common set of teams. |
| Missing history | Used previous promoted teams’ averages where available to fill gaps in early-season form for newly promoted clubs. |
| Partly recorded statistics | Treated a gap as zero only in seasons where the provider recorded that statistic in enough matches. Otherwise it counts as missing and the app shows “not recorded”. |
| Incomplete card records | Counted yellow and red cards from match events and compared the season totals with Fantasy Premier League. |
| Duplicate fixtures | Identified each league fixture by season, home team and away team so a change in kick-off time updates the existing record. |

### Feature Engineering

Features are the inputs a model uses to make a prediction. For example, a sequence of match results becomes a measure of recent form when I calculate the average points earned per game.

#### Match Outcome Prediction

| Feature | How it is calculated |
| --- | --- |
| Recent form | Average points, goals scored and conceded, goal difference, and shots on target for and against over the previous five league matches. |
| Long-term form | Average points and goal difference over the previous 38 league matches. |
| Home and away form | Average points and goals scored and conceded over the home side’s last five home games and the visiting side’s last five away games. |
| Elo rating | Team strength based on previous results and the strength of the opposition. |
| Rest days | Days since the previous league fixture, capped at 14. |

For each feature, I subtract the away team’s figure from the home team’s. If the home side averages 2.0 points per game and the away side averages 1.4, the model receives a difference of **+0.6 points per game**.

#### Player Market Valuation

The valuation models share several inputs, including age, position and playing time. The model forecasting the next market update also uses the player’s price history.

| Feature | What it captures |
| --- | --- |
| Age and experience | Age, career stage and previous Premier League seasons. |
| Position | The player’s usual starting role, based on team formations. |
| Playing time | Minutes played, starts and share of available minutes. |
| Individual performance | Attacking, creative and defensive contributions, measured per 90 minutes where appropriate. |
| Player ratings | Match ratings weighted by minutes played and changes in recent form. |
| Club strength | The club’s Elo rating and points per game. |
| Injury history | Recorded injury absences relative to the number of club matches. |
| Market history | Previous valuations, price changes and time since the last update. |

The [Feature Dictionary](docs/FEATURES.md) lists the inputs and calculations for each model.

### Preventing Data Leakage

Data leakage occurs when a model uses information it would not have had at prediction time. For example, including the result of Match 6 in a team’s recent form would give the model part of the answer it is trying to predict.

```text
          Previous five league matches           | Predict
Match 1   Match 2   Match 3   Match 4   Match 5  | Match 6
  Win      Draw       Win      Loss       Win    |    ?
   3         1         3         0         3     | points unknown
```

The team earned 10 points from five matches, an average of **2.0 points per game**. Once Match 6 finishes, its result replaces Match 1 in the five-game window used to predict Match 7.

I applied the same timing rule throughout the project.

- Match forecasts use form and Elo ratings from before kick-off.
- Player valuation inputs include only observations from before the forecast date.
- Historical tests use earlier seasons for training and later seasons for evaluation. A valuation can serve as a training outcome only once it has been published.

## Machine Learning Methodology

The match model estimates the probability of each possible result. The valuation models estimate a player’s value in euros and forecast their next published Transfermarkt valuation.

| Prediction task | Approach | Models |
| --- | --- | --- |
| Match outcome | Classification into three possible results | Random Forest |
| Player market valuation | Regression and ensemble learning | Ridge Regression, CatBoost and a weighted average of estimates |

### Match Outcome Prediction

I chose a **Random Forest** because it can capture how factors such as recent form and team strength interact. For example, a strong run of results might carry different weight depending on the gap in strength between the two teams.

Each of the 500 decision trees estimates the probabilities of a home win, draw and away win. The forest averages those estimates to produce the match forecast.

```mermaid
flowchart TD
    A[Historical match results] --> B[Compare form, team strength and rest]
    B --> C[Random Forest]
    C --> D[Home win probability]
    C --> E[Draw probability]
    C --> F[Away win probability]
```

#### League Table Prediction

Before the season starts, I use each club’s opening Elo rating and prior form to forecast all 380 league fixtures. For each team, I convert its win and draw probabilities into expected points.

**Expected points = 3 × probability of a win + 1 × probability of a draw**

A team with a 60% chance of winning, a 25% chance of drawing and a 15% chance of losing earns **2.05 expected points** for that fixture. Adding up the expected points across each club’s 38 matches gives the predicted league table.

### Player Market Valuation

I wanted to see whether a player’s performances could help predict their next valuation beyond what we already know from their last published value. I tested two ways to estimate that value, then combined their predictions with the previous valuation.

| Method | Why I used it |
| --- | --- |
| Ridge Regression | Limits how strongly the model relies on any one statistic when several inputs measure similar things, such as starts and minutes played. |
| CatBoost | Can learn more complex relationships, such as how the effect of playing time varies with a player’s age and position. |
| Weighted ensemble | Uses past forecast errors to decide how much weight to give each estimate. |

<details>
<summary><strong>Model A — Market Value Movement</strong></summary>

How much might a player’s value rise or fall? I trained Ridge Regression and CatBoost to estimate the proportional change from the last published value. Both use price history, recent form, changes in playing time and injury absences.

For example, a predicted increase of 10% on a previous value of €40 million gives an estimate of €44 million. Each algorithm produces its own estimate for the ensemble.

</details>

<details>
<summary><strong>Model B — Performance-Based Valuation</strong></summary>

What value would the model assign based on the player’s football and the wider market? The regression uses age, position, playing time, individual performance, club strength and market conditions. It excludes the player’s own previous valuation from its inputs.

The app compares the Ridge estimate with players in a similar price range using the last known value when available. For players with **at least 900 league minutes this season** and a last known value **above €5 million**, it also corrects for past errors among similarly priced players with similar minutes at the same stage of the season.

The correction uses earlier seasons’ predictions and outcomes published before the season’s first forecast. Smaller groups receive less weight. If there are no comparable past observations, the estimate stays unchanged. The ensemble still uses the original Ridge estimate before either adjustment.

</details>

<details>
<summary><strong>Model C — Weighted Ensemble</strong></summary>

The ensemble combines four estimates in euros. I tested combinations of weights in five-percentage-point increments, with the weights adding up to 100%. I selected the combination with the lowest mean absolute error (MAE), the average size of the prediction errors in euros.

Only outcomes published before the test season’s first forecast were eligible for choosing weights. For 2022/23, with no earlier forecasts to evaluate, the ensemble used the previous market value alone. That season only supplies the errors needed to set later weights. For 2023/24, the first season in the results below, the chosen weights put 100% on Model A’s Ridge estimate, so the ensemble and that model are identical.

```mermaid
flowchart TD
    A[Previous market value] --> E[Weighted average]
    B[Model A - Ridge] --> E
    C[Model A - CatBoost] --> E
    D[Model B - Unadjusted Ridge] --> E
    E --> F[Next market value forecast]
```

</details>

#### Prediction Intervals

I used the previous season’s forecast errors to estimate a range around each prediction. The target is for **80% of published valuations** to fall within their predicted ranges. Actual coverage can vary from season to season.

For example, a €50 million forecast might come with a range of €40 million to €62.5 million. These figures illustrate how to read an interval.

#### How the player rankings work

Players need at least 450 minutes this season. A player is **undervalued** when the Transfermarkt price falls below the entire performance valuation range and **overvalued** when it sits above that range. Each list ranks the largest euro gaps to the nearest edge of the range first.

The 900-minute and €5 million thresholds apply only to the extra correction. Players outside those thresholds can still receive labels. Recalculating the ranges can change a label even when the estimate stays the same.

For example, a €20m price and a €25m–€35m performance range give a gap of €5m, which sets the player’s place in the list.

The lists show each player’s market price, the performance range behind the label (“Plays like €23–67m”) and the likely next price. The range is a rough guide and not a price. Selecting a player also shows the performance value itself. **Mixed signal** marks a player whose next-price forecast doesn’t support the label.

### Model Training and Validation

I tested the models on later seasons to see how well they handled new data. For player valuations, I used an expanding training window. Each round adds another season of training data, uses the following season to choose model settings and keeps the next season for testing.

| Example round | Train the model | Choose settings | Test predictions |
| --- | --- | --- | --- |
| 1 | 2020/21–2022/23 | 2023/24 | 2024/25 |
| 2 | 2020/21–2023/24 | 2024/25 | 2025/26 |

For match predictions, I evaluate historical simulations separately from forecasts saved before kick-off. If a fixture has several saved forecasts, I score the last one made before the match began.

See the [technical methodology](docs/ML_METHODOLOGY.md) for model settings, validation rules and instructions for reproducing the results.

## Model Performance and Evaluation

I tested the models on three completed Premier League seasons, from 2023/24 to 2025/26. These results come from historical simulations using a December 2026 data snapshot. I excluded the unfinished 2026/27 season and kept live forecasts separate.

I chose the match model’s settings using 2024/25 results, so **2025/26 is the only fully unseen season** for that model. The 2023/24 and 2024/25 match scores are a softer test.

### Match Outcome Prediction

Across **1,140 fixtures**, the Random Forest correctly predicted the result **52.5%** of the time. That was 9.4 percentage points above the historical baseline and 1.7 points below the bookmaker benchmark.

I used two benchmarks. The historical baseline uses the frequency of home wins, draws and away wins in earlier matches. The bookmaker benchmark converts betting odds into probabilities after removing the bookmaker’s margin.

| Model or benchmark | Accuracy | Log loss | Brier score |
| --- | ---: | ---: | ---: |
| Historical baseline | 43.2% | 1.074 | 0.650 |
| Random Forest | 52.5% | 0.985 | 0.587 |
| Bookmaker probabilities | 54.2% | 0.966 | 0.574 |

**Accuracy** measures how often the most likely outcome was correct. **Log loss** penalises confident mistakes more heavily. The **Brier score** measures the squared errors across all three outcome probabilities. Higher accuracy is better, while lower log loss and Brier scores are better.

#### Random Forest by season

| Season | Matches | Accuracy | Log loss | Brier score |
| --- | ---: | ---: | ---: | ---: |
| 2023/24 | 380 | 56.3% | 0.944 | 0.557 |
| 2024/25 | 380 | 53.7% | 0.981 | 0.584 |
| 2025/26 (fully unseen) | 380 | 47.6% | 1.031 | 0.621 |

Accuracy fell from 56.3% to 47.6% over the three seasons. In every season, the Random Forest recorded lower log loss than the historical baseline, while bookmaker probabilities recorded the lowest log loss.

### Player Market Valuation

I compared **4,491 forecasts** with the next published Transfermarkt valuation. The same player can appear on multiple forecast dates. The baseline simply carries forward the player’s last published value.

**Mean absolute error (MAE)** measures how far predictions were from published values on average, regardless of whether they were too high or too low. A lower MAE is better.

| Model or benchmark | MAE | Reduction in MAE vs. baseline |
| --- | ---: | ---: |
| Previous market value | €2.916m | — |
| Model A — Ridge Regression | €2.496m | 14.4% |
| Model A — CatBoost | **€2.379m** | **18.4%** |
| Model C — Weighted Ensemble | €2.411m | 17.3% |

The ensemble reduced the average error by approximately **€505,000 per forecast** compared with the baseline. CatBoost had the lowest overall error, averaging about €32,500 less per forecast than the ensemble.

#### Ensemble by season

| Season | Forecasts | Baseline MAE | Ensemble MAE | Reduction in MAE |
| --- | ---: | ---: | ---: | ---: |
| 2023/24 | 1,519 | €2.408m | €2.337m | 3.0% |
| 2024/25 | 1,463 | €2.857m | €2.219m | 22.3% |
| 2025/26 | 1,509 | €3.484m | €2.672m | 23.3% |

The ensemble improved on the baseline in all three seasons. The size of that improvement varied considerably, from 3.0% in the first season to over 22% in each of the following two.

#### Prediction interval coverage

The model aims to capture 80% of published valuations within its predicted ranges. Coverage measures how often the next published value actually fell inside the range.

| Season | Target coverage | Actual coverage |
| --- | ---: | ---: |
| 2023/24 | 80% | 89.2% |
| 2024/25 | 80% | 86.7% |
| 2025/26 | 80% | 78.5% |

Coverage exceeded the target in the first two seasons and fell 1.5 percentage points short in 2025/26.

### Evaluation Limitations

Historical records can include later corrections, and provider publication dates are sometimes unavailable. These tests therefore approximate what the models could have known at the time. The valuation results measure how closely the forecasts tracked Transfermarkt’s published estimates. They cannot establish a player’s true financial worth.

The [seasonal valuation review](docs/EVALUATION.md#seasonal-valuation-review) compares players at the same point in the season, checks how often prices moved in the predicted direction and shows how much evidence supports each result. The review reads saved forecasts without retraining. The [evaluation report](docs/EVALUATION.md) also covers the frozen benchmarks and reproducibility checks.

## System Architecture and Technology Stack

Python scripts collect football data from multiple sources, match records across providers and store the results in PostgreSQL. The training pipeline uses that history to build features, train models and evaluate their predictions.

The web application runs independently of data collection and training. FastAPI retrieves statistics and previously generated predictions from PostgreSQL. React displays them in match previews, player profiles and team dashboards.

### Technology Stack

| Category | Technology | Purpose |
| --- | --- | --- |
| Programming languages | Python, JavaScript, SQL | Data processing, application development and database queries |
| Data processing | Pandas, NumPy | Data manipulation and numerical calculations |
| Data integration | RapidFuzz, Unidecode | Player matching and name standardisation |
| Machine learning | Scikit-learn, CatBoost | Model training, prediction and evaluation |
| Database | PostgreSQL | Relational data storage |
| Database connectivity | SQLAlchemy, Psycopg | Database connections and query execution |
| Backend | FastAPI, Uvicorn | Building and serving the REST API |
| Frontend | React, Vite, CSS | Building and styling the interactive interface |
| Testing | Pytest | Automated tests and regression checks |
| Containerisation | Docker, Docker Compose | Reproducible local application setup |

### Deployment

Vercel hosts FotGenie’s React website and FastAPI backend. The API reads football statistics and precomputed predictions from PostgreSQL on Neon, so visitors can explore the results without running the models locally.

Data collection and model training run separately from the website. GitHub Actions supports scheduled and manual data refreshes, while Cloudflare R2 stores the working data privately.

| Component | Service | Purpose |
| --- | --- | --- |
| Frontend | Vercel | Hosts the React application |
| Backend | Vercel | Serves the FastAPI endpoints |
| Database | Neon PostgreSQL | Stores statistics and precomputed predictions |
| Data storage | Cloudflare R2 | Stores working datasets and database backups |
| Automation | GitHub Actions | Refreshes data and publishes updates |

See the [Deployment Guide](docs/DEPLOYMENT.md) for configuration and setup instructions.

### Reproducibility

The project supports two local setups.

- **Application demo** — Docker Compose runs the web application with read-only access to a prepared PostgreSQL snapshot containing statistics and precomputed predictions.
- **Development and training** — Data collection updates the development database. To reproduce a model run, the training pipeline uses a frozen copy of the inputs, pinned dependency versions and a temporary PostgreSQL database.

## Getting Started

### Explore the live application

Visit **[FotGenie ↗](https://fotgenie.vercel.app/)** to explore match predictions, player valuations, club statistics and historical model performance. No installation or local database setup is required.

### Run the application locally with Docker

You’ll need [Git](https://git-scm.com/), [Docker Desktop](https://www.docker.com/products/docker-desktop/) with Docker Compose v2, and a copy of `website.dump` from the project maintainer. **The database snapshot is distributed separately from the repository.** It contains the statistics and precomputed predictions used by the demo.

#### 1. Clone the repository

```bash
git clone https://github.com/TugboatCusta/Football-data-analysis.git
cd Football-data-analysis
```

#### 2. Add the database snapshot

Create a folder named `snapshot` in the project root, alongside `compose.yaml`. Place the file at `snapshot/website.dump`.

#### 3. Start the application

Start Docker Desktop, then run the following command from the project root.

```bash
docker compose up --build -d
```

On first startup, Docker Compose builds the application and restores the snapshot into PostgreSQL. The web service starts once the database is ready.

#### 4. Open FotGenie

Visit [http://localhost:8080](http://localhost:8080). If the page is unavailable, run `docker compose ps` to check the services and `docker compose logs database` to inspect the restore logs.

#### 5. Stop the application

```bash
docker compose down
```

Docker keeps the restored database in a named volume. Run `docker compose up -d` to start the demo again. Replacing `website.dump` alone won’t update an existing database.

### Reproduce the machine learning models

Model training runs independently of the demo and requires a separate frozen training dataset. The [Machine Learning Methodology guide](docs/ML_METHODOLOGY.md) covers Python and PostgreSQL setup, training commands and how to compare results across runs.

## Challenges and Limitations

| Challenge | Approach and limitations |
| --- | --- |
| **Data consistency** | I used fuzzy matching, standardised names and manual review to link players across providers with different identifiers. |
| **Historical data availability** | Gaps in historical contract and injury records limit which features the models can use consistently across seasons. |
| **Partly recorded statistics** | The app shows these gaps as missing, but the valuation model still treats two of them as zero (tackles won in 2021/22 and ball recoveries in 2022/23 and 2023/24). Correcting this is the next step for that model. |
| **Data leakage** | Chronological validation and forecast cutoffs help exclude future information. Later corrections to historical records can still affect backtests. |
| **Football unpredictability** | Historical statistics cannot fully capture tactical changes, unexpected injuries or individual mistakes. |
| **Market valuation subjectivity** | Transfermarkt valuations reflect judgements about factors beyond measurable on-pitch performance. |
| **Model complexity** | The weighted ensemble improved on the previous market value baseline, but CatBoost alone achieved a slightly lower average error. |
| **Model generalisation** | Prediction accuracy varied across seasons, highlighting the need to monitor performance as new results come in. |

## Future Improvements

- Retrain the valuation model with unrecorded statistics treated as missing.
- Evaluate predictions against newly completed matches and published player valuations.
- Expand historical data coverage across additional seasons.
- Investigate goalkeeper-specific performance metrics.
- Improve probability calibration and prediction intervals.
- Test how well the models perform in other football leagues.
- Monitor data quality and model performance over time.
