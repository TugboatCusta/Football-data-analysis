# Rows for the player valuation models (hybrid valuation plan, Phase 1).
# One row per player per forecast date (25 Sep, 1 Dec, 1 Mar, 20 May). Every input comes from data dated strictly
# before that day, so matches on the day itself are left out. The label is the first Transfermarkt price published
# on or after the day, within LABEL_DAYS.
# Plain code shared by Value_players.py and tests/test_valuation_leaks.py.

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

from Build_player_seasons import BROAD_GROUP, engine, formation_group
from Build_player_tables import season_of
from Load_sportmonks import team_map

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
ID = "player_id"
FORECAST_DAYS = [(9, 25), (12, 1), (3, 1), (5, 20)]
WINDOWS = {(9, 25): "Autumn", (12, 1): "Winter", (3, 1): "Spring", (5, 20): "Season end"}
# Transfermarkt revises most values every few months; a price further out answers a different question
LABEL_DAYS = 200
# a price older than this describes a different player (before a breakthrough or a long injury)
PRICE_DAYS = 365
SEASON_MINUTES = 38 * 90
STATS = ["goals", "assists", "shots_total", "shots_on_target", "key_passes", "big_chances_created",
         "successful_dribbles", "tackles_won", "interceptions", "clearances", "duels_won", "aerials_won",
         "ball_recoveries", "saves"]
FPL = ["bonus", "clean_sheets", "xg", "xa"]
CHANGE = ["goals", "assists", "xg", "xa"]
PERCENTILES = ["rating", "goals90", "assists90", "key_passes90", "interceptions90", "duels_won90", "saves90"]


@dataclass
class Sources:
    matches: pd.DataFrame
    prices: pd.DataFrame
    moves: pd.DataFrame
    elo: pd.DataFrame
    injuries: pd.DataFrame

    # everything known before day; used by the leak tests to replay a past date
    def before(self, day):
        return replace(self, **{k: getattr(self, k)[getattr(self, k).day < day]
                                for k in ("matches", "prices", "moves", "elo", "injuries")})


def london_day(s):
    return pd.to_datetime(s, utc=True).dt.tz_convert("Europe/London").dt.tz_localize(None).dt.normalize()


def forecast_dates(season):
    y = int(season[:4])
    return [pd.Timestamp(y + (m < 8), m, d) for m, d in FORECAST_DAYS]


# the window a day falls in: the latest forecast date on or before it (before 25 Sep counts as Autumn)
def window_of(day):
    passed = [d for d in forecast_dates(season_of(day)) if d <= day]
    return WINDOWS[(passed[-1].month, passed[-1].day)] if passed else "Autumn"


def load(db=None):
    # one consistent read-only snapshot of the database
    with (db if db is not None else engine()).connect().execution_options(isolation_level="REPEATABLE READ") as c:
        c.exec_driver_sql("SET TRANSACTION READ ONLY")
        pm = pd.read_sql(text("""
            SELECT m.*, f.home_goals, f.away_goals, f.home_formation, f.away_formation,
                   p.birth_date AS dob, p.player_name AS display_name
            FROM sportmonks_player_matches m
            JOIN sportmonks_fixtures f USING (sportmonks_fixture_id)
            JOIN players p ON p.player_id = m.player_id
            WHERE m.league = 'Premier League' AND m.minutes_played > 0
              AND f.home_goals IS NOT NULL AND f.away_goals IS NOT NULL
        """), c)
        gw = pd.read_sql(text("""
            SELECT p.player_id, g.season, g.kickoff_time, g.bonus, g.clean_sheets,
                   g.expected_goals AS xg, g.expected_assists AS xa
            FROM raw_fpl_gameweeks g
            JOIN raw_fpl_players r ON g.season = r.season AND g.element = r.id
            JOIN players p ON p.fpl_code = r.code
            WHERE g.minutes > 0
        """), c)
        # Use the same source as the web app. Each forecast applies its own date cutoff.
        prices = pd.read_sql(text("""
            SELECT p.player_id, v.date AS day, v.market_value_in_eur / 1e6 AS actual
            FROM raw_tm_valuations v JOIN players p ON p.tm_player_id = v.player_id
            WHERE v.market_value_in_eur > 0
        """), c)
        moves = pd.read_sql(text("""
            SELECT p.player_id, t.transfer_date AS day, t.to_club_id AS club_id
            FROM raw_tm_transfers t JOIN players p ON p.tm_player_id = t.player_id
            WHERE t.transfer_date IS NOT NULL
        """), c)
        elo = pd.read_sql(text("""
            SELECT match_date AS day, home_team AS club, home_elo_after AS elo FROM elo_ratings
            UNION ALL
            SELECT match_date, away_team, away_elo_after FROM elo_ratings
        """), c)
        injuries = pd.read_sql(text("""
            SELECT DISTINCT s.player_id, s.season, f.kickoff_utc
            FROM sportmonks_sidelined s JOIN sportmonks_fixtures f USING (sportmonks_fixture_id)
            WHERE s.league = 'Premier League' AND s.category = 'injury' AND s.player_id IS NOT NULL
        """), c)

    for frame in (pm, gw, prices, moves, injuries):
        frame[ID] = frame[ID].astype(int)
    pm["day"] = london_day(pm.kickoff_utc)
    gw["day"] = london_day(gw.kickoff_time)
    injuries["day"] = london_day(injuries.kickoff_utc)
    for frame in (prices, moves, elo):
        frame["day"] = pd.to_datetime(frame.day)
    # a player linked to two Transfermarkt rows on one date keeps the higher value; report it
    dupes = prices.duplicated([ID, "day"], keep=False).sum()
    if dupes:
        print(f"Same player and date twice in raw_tm_valuations: {dupes} rows, highest kept")
    prices = prices.sort_values([ID, "day", "actual"]).drop_duplicates([ID, "day"], keep="last")

    pm["dob"] = pd.to_datetime(pm.dob)
    pm["club"] = pm.team.map(team_map(set(pm.team)))
    home = pm.home_away.eq("home")
    diff = (pm.home_goals - pm.away_goals).where(home, pm.away_goals - pm.home_goals)
    pm["points"] = np.select([diff.gt(0), diff.eq(0)], [3, 1], 0)
    formation = pm.home_formation.where(home, pm.away_formation)
    pm["role"] = [formation_group(f, slot) if start else None
                  for f, slot, start in zip(formation, pm.formation_field, pm.starter)]
    pm["rated"] = pm.minutes_played.where(pm.rating.notna())
    pm["weighted"] = pm.rating * pm.rated
    # Known problem, kept on purpose: gaps in partly recorded stats (tackles won 2021-22, ball recoveries 2022-24) still
    # count as 0 here, the inputs the model was tested with. Leaving them unknown fails the label gate, see AUDIT.md.
    for stat in STATS:
        some = pm[stat].notna().groupby(pm.season).transform("any")
        pm[stat] = pm[stat].where(pm[stat].notna() | ~some, 0)
    pm["captain"] = pm.captain.eq(True).astype(int)
    pm["starter"] = pm.starter.eq(True).astype(int)

    # FPL has no expected goals before 2022-23: missing, never zero
    gw.loc[gw.season < "2022-23", ["xg", "xa"]] = np.nan
    keys = [ID, "season", "day"]
    gw = gw[keys + FPL].drop_duplicates()
    ambiguous = gw.duplicated(keys, keep=False)
    pm = pm.merge(gw[~ambiguous], how="left", on=keys, validate="m:1")

    clubs = pd.read_csv(PROJECT_DIR / "Data/Mappings/PL/teams.csv")
    moves["club"] = moves.club_id.map(dict(zip(clubs.tm_club_id, clubs.matches_name)))
    return Sources(pm, prices.reset_index(drop=True), moves, elo, injuries)


# last season's rating and minutes share, and Premier League seasons before this one
def previous(known, season):
    last = known[known.season == f"{int(season[:4]) - 1}-{season[2:4]}"]
    g = last.groupby(ID)
    out = g[["minutes_played", "rated", "weighted"]].sum(min_count=1)
    out["previous_rating"] = out.weighted / out.rated
    out["previous_share"] = out.minutes_played / SEASON_MINUTES
    for stat in CHANGE:
        # a rate only when every one of his matches has the stat, so gaps don't dilute it
        full = g[stat].count().eq(g.size())
        out["previous_" + stat + "90"] = (g[stat].sum(min_count=1) * 90 / out.minutes_played).where(full)
    seasons = known[known.season < season].groupby(ID).season.nunique().rename("experience")
    return out.filter(like="previous_").join(seasons, how="outer")


# the last price published before day, the change from the price before it, and how old it is
def prices_at(prices, day):
    known = prices[prices.day < day].sort_values("day").copy()
    known["momentum"] = np.log(known.actual / known.groupby(ID).actual.shift())
    last = known.drop_duplicates(ID, keep="last").set_index(ID)
    out = pd.DataFrame({"prior": last.actual, "prior_day": last.day, "days_since": (day - last.day).dt.days,
                        "momentum": last.momentum})
    return out[out.days_since <= PRICE_DAYS]


def club_elo(elo, day):
    known = elo[elo.day < day].sort_values("day")
    return known.drop_duplicates("club", keep="last").set_index("club").elo


def features(src, season, day):
    known = src.matches[src.matches.day < day]
    sub = known[known.season == season].sort_values(["day", ID])
    if sub.empty:
        return pd.DataFrame()
    g = sub.groupby(ID)
    totals = g[STATS + FPL + ["minutes_played", "weighted", "rated", "starter", "captain"]].sum(min_count=1)
    # club and position as at the day: his latest match, so a January move counts from his first game for the new club
    x = g[["display_name", "club", "position", "dob"]].last().join(totals)
    x["minutes"] = x.minutes_played
    x["age"] = (day - x.dob).dt.days / 365.25
    x["rating"] = x.weighted / x.rated
    x["rating_sd"] = g.rating.std().where(g.rating.count() >= 5)
    # most common starting role from the formations he started in; else his listed position
    roles = sub.dropna(subset=["role"]).groupby([ID, "role"]).size().rename("n").reset_index()
    role = roles.sort_values(["n", "role"]).drop_duplicates(ID, keep="last").set_index(ID).role
    x["pos"] = role.reindex(x.index).fillna(x.position.map(BROAD_GROUP)).fillna("Unknown")

    games = sub.drop_duplicates(["sportmonks_fixture_id", "club"])
    x = x.join(games.groupby("club").points.agg(games="size", ppg="mean"), on="club")
    x["elo"] = x.club.map(club_elo(src.elo, day))
    x["share"] = x.minutes / (x.games * 90)
    x["start_share"] = x.starter / x.games
    x["captain_share"] = x.captain / x.games
    x["minutes_k"] = x.minutes / 1000
    x["age_sq"] = (x.age - 25) ** 2
    x["young"] = (21 - x.age).clip(lower=0)
    x["older"] = (x.age - 29).clip(lower=0)

    for stat in STATS:
        x[stat + "90"] = x[stat] * 90 / x.minutes
    # FPL rates over the matches the weekly feed covers (it stalls at times), if they hold half his minutes or more
    for stat in FPL:
        seen = sub.minutes_played.where(sub[stat].notna()).groupby(sub[ID]).sum()
        x[stat + "90"] = (x[stat] * 90 / seen).where(seen >= x.minutes / 2)

    x = x.join(previous(known, season))
    # the first season of match data can't tell a newcomer from a veteran: unknown, not zero
    first = season == src.matches.season.min()
    x["experience"] = np.nan if first else x.experience.fillna(0)
    x["new_to_pl"] = np.nan if first else x.experience.eq(0)
    x["share_change"] = x.share - x.previous_share
    x["rating_change"] = x.rating - x.previous_rating
    for stat in CHANGE:
        x["delta_" + stat] = x[stat + "90"] - x["previous_" + stat + "90"]

    # recent form: his club's last five league games, a missed game counting as zero minutes
    fixtures = sub[["club", "day"]].drop_duplicates().groupby("club").tail(5)
    recent = sub.merge(fixtures, on=["club", "day"]).groupby([ID, "club"])
    keys = pd.MultiIndex.from_arrays([x.index, x.club])
    last5 = x.club.map(fixtures.groupby("club").size())
    x["form_rating"] = recent.rating.mean().reindex(keys).to_numpy()
    x["recent_share"] = recent.minutes_played.sum().reindex(keys).fillna(0).to_numpy() / (90 * last5)
    x["start_change"] = recent.starter.sum().reindex(keys).fillna(0).to_numpy() / last5 - x.start_share

    hurt = src.injuries[(src.injuries.day < day) & (src.injuries.season == season)]
    x["injury_share"] = hurt.groupby(ID).size().reindex(x.index, fill_value=0) / x.games

    joined = src.moves[(src.moves.day < day) & src.moves.club.notna()].groupby([ID, "club"]).day.max()
    x["tenure"] = (day - joined.reindex(keys)).dt.days.to_numpy() / 365.25

    x = x.join(prices_at(src.prices, day))
    x["log_prior"] = np.log(x.prior)

    # enough football to judge: 4 club games and 450 of the club's minutes (about 13%)
    x = x[(x.games >= 4) & (x.share >= 450 / SEASON_MINUTES) & x.age.between(15, 45)].copy()
    if x.empty:
        return pd.DataFrame()
    for col in PERCENTILES:
        x["pct_" + col] = x.groupby("pos")[col].rank(pct=True)
    x["season"], x["day"], x["window"] = season, day, window_of(day)
    return x.drop(columns=["minutes_played", "weighted", "rated", "position"]).reset_index()


# the first price published on or after the day, within LABEL_DAYS
def label(x, prices, day):
    future = prices[(prices.day >= day) & (prices.day < day + pd.Timedelta(days=LABEL_DAYS))].sort_values("day")
    first = future.drop_duplicates(ID)[[ID, "day", "actual"]].rename(columns={"day": "published"})
    return x.merge(first, on=ID, how="left", validate="1:1")


# every forecast date before today; rows whose next price hasn't been published yet keep actual = NaN
def build(src, today=None):
    today = today or max(src.matches.day.max(), src.prices.day.max()) + pd.Timedelta(days=1)
    parts = []
    for season in sorted(src.matches.season.unique()):
        for day in forecast_dates(season):
            if day > today:
                continue
            x = features(src, season, day)
            if not x.empty:
                parts.append(label(x, src.prices, day))
    rows = pd.concat(parts, ignore_index=True)
    # a label only counts once it has been published before today
    rows.loc[rows.published >= today, ["actual", "published"]] = np.nan
    rows["changed"] = rows.actual.ne(rows.prior) & rows.actual.notna() & rows.prior.notna()
    return rows


def coverage(rows):
    return rows.groupby(["season", "window"], sort=False).agg(
        players=(ID, "size"), labelled=("actual", "count"), with_price=("prior", "count"),
        price_changed=("changed", "sum"), new_to_pl=("new_to_pl", lambda s: s.sum(min_count=1)),
        days_to_label=("published", lambda s: (s - rows.loc[s.index, "day"]).dt.days.median()))
