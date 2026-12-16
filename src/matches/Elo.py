# Build pre-match Elo ratings for every match in the matches table into elo_ratings.
# Each row holds both teams' ratings before kickoff (used by the model) and after the match.
# Ratings are first played through 2010-11 to 2019-20 (openfootball results on GitHub) so 2020-21 starts
# from real ratings instead of everyone at 1500. Only our own matches are saved.
# Settings were picked on the training seasons only (2021-22 to 2023-24).
# Re-running replaces the table. --dry-run builds and checks without writing.

import argparse
import json
import os
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent

START = 1500      # every team's rating when our data begins
K = 15            # how fast ratings move after a result
HOME_BONUS = 60   # rating points added to the home side when working out the expected result
SUMMER_PULL = 1 / 3   # share of the gap to 1500 removed each summer, because squads change

SEED_SEASONS = range(2010, 2020)   # 2010-11 to 2019-20, only used to warm the ratings up instead of setting team rating to 1500 in 20-21 season
SEED_URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/en.1.json"


def engine():
    load_dotenv(PROJECT_DIR / ".env")
    return create_engine(URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", "football"),
    ))


# older Premier League results; openfootball uses full club names, mapped to ours via the teams table
def load_seed_matches(names):
    rows = []
    for year in SEED_SEASONS:
        season = f"{year}-{str(year + 1)[-2:]}"
        with urllib.request.urlopen(SEED_URL.format(season=season), timeout=60) as r:
            data = json.load(r)
        for x in data["matches"]:
            hg, ag = x["score"]["ft"]
            rows.append({"season": season, "match_date": x["date"],
                         "home_team": names.get(x["team1"], x["team1"]), "away_team": names.get(x["team2"], x["team2"]),
                         "home_goals": hg, "away_goals": ag, "result": "H" if hg > ag else "A" if ag > hg else "D"})
    seed = pd.DataFrame(rows)
    seed["match_date"] = pd.to_datetime(seed["match_date"])
    seed = seed.sort_values("match_date").reset_index(drop=True)
    # negative ids so they can never clash with real match ids
    seed.insert(0, "match_id", -np.arange(1, len(seed) + 1))
    return seed


# home side's expected score (win 1, draw 0.5, loss 0)
def expected_home(home_elo, away_elo):
    return 1 / (1 + 10 ** ((away_elo - home_elo - HOME_BONUS) / 400))


# a 3-0 moves ratings more than a 1-0, but not three times as much
def margin_multiplier(goal_diff):
    return np.log1p(abs(goal_diff)) + 1


def new_season(ratings, teams_now, teams_before):
    ratings = {t: r + (START - r) * SUMMER_PULL for t, r in ratings.items()}
    # promoted teams start where the relegated teams ended, pulled the same way
    relegated = teams_before - teams_now
    promoted_start = np.mean([ratings[t] for t in relegated]) if relegated else START
    for t in teams_now - teams_before:
        ratings[t] = promoted_start
    return ratings


def build(m):
    teams_by_season = m.groupby("season")["home_team"].apply(set)
    ratings, season, rows = {}, None, []
    for r in m.itertuples():
        if r.season != season:
            if season is not None:
                ratings = new_season(ratings, teams_by_season[r.season], teams_by_season[season])
            season = r.season
        home = ratings.setdefault(r.home_team, START)
        away = ratings.setdefault(r.away_team, START)
        exp = expected_home(home, away)
        actual = {"H": 1.0, "D": 0.5, "A": 0.0}[r.result]
        change = K * margin_multiplier(r.home_goals - r.away_goals) * (actual - exp)
        ratings[r.home_team], ratings[r.away_team] = home + change, away - change
        rows.append((r.match_id, home, away, exp, home + change, away - change))

    elo = pd.DataFrame(rows, columns=["match_id", "home_elo", "away_elo", "home_expected", "home_elo_after", "away_elo_after"])
    elo["diff_elo"] = elo["home_elo"] - elo["away_elo"]
    out = m[["match_id", "season", "match_date", "home_team", "away_team"]].merge(elo, on="match_id")
    cols = ["match_id", "season", "match_date", "home_team", "away_team",
            "home_elo", "away_elo", "diff_elo", "home_expected", "home_elo_after", "away_elo_after"]
    return out[cols]


def checks(m, elo):
    print("\nChecks")
    assert len(elo) == len(m), "row count differs from matches"
    print(f"  rows: {len(elo)} ratings vs {len(m)} matches")

    # each team's rating before a match must equal its rating after its previous match (same season)
    long = pd.concat([
        elo[["season", "match_date", "match_id", "home_team", "home_elo", "home_elo_after"]].set_axis(["season", "date", "id", "team", "before", "after"], axis=1),
        elo[["season", "match_date", "match_id", "away_team", "away_elo", "away_elo_after"]].set_axis(["season", "date", "id", "team", "before", "after"], axis=1),
    ]).sort_values(["team", "date", "id"])
    prev_after = long.groupby(["team", "season"])["after"].shift(1)
    linked = prev_after.notna()
    assert np.allclose(long.loc[linked, "before"], prev_after[linked]), "a rating changed between matches"
    print("  pre-match ratings only use results from earlier matches")

    # points only move between the two teams, so the average stays at 1500 within a season
    print(f"  average rating across all matches: {long['before'].mean():.1f}")

    # does Elo's expected score line up with results? (lower is better; 0.25 = coin flip)
    actual = m.set_index("match_id")["result"].map({"H": 1.0, "D": 0.5, "A": 0.0})
    brier = ((elo.set_index("match_id")["home_expected"] - actual) ** 2).groupby(elo.set_index("match_id")["season"]).mean()
    print("  Elo prediction error by season (0.25 = coin flip):")
    print(brier.round(3).to_string())


def latest_table(elo):
    long = pd.concat([
        elo[["match_date", "home_team", "home_elo_after"]].set_axis(["date", "team", "elo"], axis=1),
        elo[["match_date", "away_team", "away_elo_after"]].set_axis(["date", "team", "elo"], axis=1),
    ])
    season = elo["season"].max()
    current = set(elo.loc[elo["season"] == season, "home_team"])
    last = long.sort_values("date").groupby("team").last()
    last = last[last.index.isin(current)].sort_values("elo", ascending=False)
    print(f"\nCurrent ratings ({season}, after each team's latest match):")
    print(last["elo"].round(0).astype(int).to_string())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="build and check without writing to the database")
    args = parser.parse_args()

    eng = engine()
    m = pd.read_sql("SELECT match_id, season, match_date, home_team, away_team, home_goals, away_goals, result "
                    "FROM matches ORDER BY match_date, match_id", eng)
    m["match_date"] = pd.to_datetime(m["match_date"])

    names = pd.read_sql("SELECT team_name, matches_name FROM teams", eng)
    seed = load_seed_matches(dict(zip(names["team_name"], names["matches_name"])))
    print(f"Warm-up: {len(seed)} matches from {seed['season'].min()} to {seed['season'].max()}")
    assert len(seed) == 380 * len(SEED_SEASONS), "a warm-up season is incomplete"

    elo = build(pd.concat([seed, m], ignore_index=True))
    elo = elo[elo["match_id"] > 0].reset_index(drop=True)
    first = elo[elo["season"] == elo["season"].min()]
    print("Starting ratings for 2020-21:")
    start = pd.concat([first[["home_team", "home_elo"]].set_axis(["team", "elo"], axis=1),
                       first[["away_team", "away_elo"]].set_axis(["team", "elo"], axis=1)]).groupby("team").first()
    print(start["elo"].sort_values(ascending=False).round(0).astype(int).to_string())
    checks(m, elo)
    latest_table(elo)

    if not args.dry_run:
        with eng.begin() as conn:
            elo.to_sql("elo_ratings", conn, if_exists="replace", index=False)
        print(f"\nSaved {len(elo)} rows to elo_ratings")


if __name__ == "__main__":
    main()
