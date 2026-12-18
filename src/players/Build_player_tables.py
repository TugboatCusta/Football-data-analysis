# Build player tables from the raw inputs and accepted identity decisions.
# players: one row per real person. player_season_stats: one row per player, season and club.
# Mapped prices are used in memory for historical season-end values only.
# Names are kept exactly as the sources write them. Existing FPL codes keep their IDs.
# --dry-run builds and checks without writing.

import argparse
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
CURRENT_SEASON = "2026-27"

# FPL column -> our column name; summed per player, season and club
STATS = {
    "minutes": "minutes",
    "starts": "starts",
    "goals_scored": "goals",
    "assists": "assists",
    "expected_goals": "expected_goals",
    "expected_assists": "expected_assists",
    "expected_goal_involvements": "expected_goal_involvements",
    "expected_goals_conceded": "expected_goals_conceded",
    "clean_sheets": "clean_sheets",
    "goals_conceded": "goals_conceded",
    "own_goals": "own_goals",
    "penalties_saved": "penalties_saved",
    "penalties_missed": "penalties_missed",
    "saves": "saves",
    "yellow_cards": "yellow_cards",
    "red_cards": "red_cards",
    "tackles": "tackles",                     # 2025-26 onwards
    "recoveries": "recoveries",               # 2025-26 onwards
    "clearances_blocks_interceptions": "clearances_blocks_interceptions",
    "defensive_contribution": "defensive_contribution",
    "bonus": "fpl_bonus",
    "bps": "fpl_bps",
    "total_points": "fpl_points",
    "influence": "fpl_influence",
    "creativity": "fpl_creativity",
    "threat": "fpl_threat",
    "ict_index": "fpl_ict_index",
}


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


def season_of(d):
    d = pd.Timestamp(d)
    start = d.year if d.month >= 8 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def assign_ids(players, existing):
    for frame, key in [(existing, "player_id"), (existing, "fpl_code"), (players, "fpl_code")]:
        if frame[key].isna().any() or not frame[key].is_unique:
            raise ValueError(f"Missing or duplicate {key} in player identities")
    if players.empty:
        raise ValueError("Empty player feed")
    ids = dict(zip(existing["fpl_code"], existing["player_id"]))
    next_id = max(ids.values(), default=0) + 1
    for code in players["fpl_code"]:
        if code not in ids:
            ids[code] = next_id
            next_id += 1
    return players.assign(player_id=players["fpl_code"].map(ids))


def build_players(raw_fpl, matches, tm, existing):
    p = raw_fpl[raw_fpl["position"].notna()].sort_values("season")
    p["player_name"] = (p["first_name"].fillna("") + " " + p["second_name"].fillna("")).str.strip()
    latest = p.groupby("code").last()
    players = pd.DataFrame({
        "fpl_code": latest.index,
        "player_name": latest["player_name"].values,     # FPL full name, as written
        "known_as": latest["web_name"].values,           # short name FPL shows, e.g. "Raya"
        "fpl_position": p.groupby("code")["position"].agg(lambda s: s.mode().iloc[0]).reindex(latest.index).values,
        "fpl_birth_date": p.groupby("code")["birth_date"].first().reindex(latest.index).values,
        "first_season": p.groupby("code")["season"].min().reindex(latest.index).values,
        "last_season": p.groupby("code")["season"].max().reindex(latest.index).values,
    })
    players = players.merge(matches[["fpl_code", "tm_player_id", "match_method"]], on="fpl_code", how="left")
    tm = tm.rename(columns={"name": "tm_name", "position": "tm_position", "sub_position": "tm_sub_position",
                            "date_of_birth": "tm_birth_date", "foot": "preferred_foot",
                            "country_of_citizenship": "nationality"})
    players = players.merge(tm[["player_id", "tm_name", "tm_birth_date", "tm_position", "tm_sub_position",
                                "preferred_foot", "height_in_cm", "nationality"]],
                            left_on="tm_player_id", right_on="player_id", how="left").drop(columns="player_id")

    # Transfermarkt has a birth date for everyone; FPL fills in the few unmatched players
    players["birth_date"] = pd.to_datetime(players["tm_birth_date"]).fillna(pd.to_datetime(players["fpl_birth_date"])).dt.date
    players = players.drop(columns=["tm_birth_date", "fpl_birth_date"])
    players["match_method"] = players["match_method"].fillna("not matched")
    players["tm_player_id"] = players["tm_player_id"].astype("Int64")

    players = players.sort_values(["last_season", "player_name", "fpl_code"], ascending=[False, True, True])
    return assign_ids(players, existing).sort_values("player_id").reset_index(drop=True)


def build_season_stats(raw_fpl, gws, players, teams):
    fpl_to_team = {n.strip(): row.team_name for row in teams.itertuples() for n in row.fpl_names.split(";")}
    code_to_id = dict(zip(players["fpl_code"], players["player_id"]))
    stat_cols = list(STATS)

    # past seasons: add up the gameweeks per club, so a mid-season move gives one row per club
    # the archive repeats some rows (e.g. Kroupi, 2025-26 gameweeks 1-9), so drop exact repeats
    gws = gws.drop_duplicates(["season", "element", "fixture"])
    g = gws[gws["season"] != CURRENT_SEASON].merge(raw_fpl[["season", "id", "code"]], left_on=["season", "element"],
                                                   right_on=["season", "id"])
    g["played"] = (g["minutes"] > 0).astype(int)
    # date order, so the price at the end of the season really is the last one
    g = g.sort_values(["season", "kickoff_time"])
    past = g.groupby(["code", "season", "team"]).agg(
        **{c: (c, "sum") for c in stat_cols if c in g}, appearances=("played", "sum"),
        fpl_price_end=("value", "last")).reset_index()
    # a stat FPL didn't record yet (xG before 2022-23, tackles before 2025-26) stays empty, not 0
    for c in stat_cols:
        if c in g:
            missing = g.groupby("season")[c].apply(lambda s: s.isna().all())
            past.loc[past["season"].isin(missing[missing].index), c] = None
    # FPL started xG and starts at gameweek 16 of 2022-23 (0 before that), so that season's total would be
    # only part of a season: leave it empty rather than misleading
    for c in ["expected_goals", "expected_assists", "expected_goal_involvements", "expected_goals_conceded", "starts"]:
        if c in g:
            first_gw = g[pd.to_numeric(g[c], errors="coerce") > 0].groupby("season")["gameweek"].min()
            partial = first_gw[first_gw > 1].index
            past.loc[past["season"].isin(partial), c] = None

    # this season: the gameweek archive lags behind, so use the live season totals at the current club
    cur = raw_fpl[(raw_fpl["season"] == CURRENT_SEASON) & raw_fpl["position"].notna()].copy()
    cur = cur.drop(columns="team").rename(columns={"team_name": "team", "now_cost": "fpl_price_end"})
    cur["appearances"] = None
    cur = cur[["code", "season", "team", "appearances", "fpl_price_end"] + [c for c in stat_cols if c in cur]]

    s = pd.concat([past, cur], ignore_index=True)
    s["team_name"] = s["team"].map(fpl_to_team)
    s["player_id"] = s["code"].map(code_to_id)
    s = s[s["player_id"].notna()]                      # drops the 2024-25 managers
    s["fpl_price_end"] = s["fpl_price_end"] / 10       # FPL stores 5.5m as 55
    s = s.rename(columns=STATS)
    # counts are whole numbers; Int64 keeps them whole while allowing empty values
    counts = ["appearances", "minutes", "starts", "goals", "assists", "clean_sheets", "goals_conceded", "own_goals",
              "penalties_saved", "penalties_missed", "saves", "yellow_cards", "red_cards", "tackles", "recoveries",
              "clearances_blocks_interceptions", "defensive_contribution", "fpl_bonus", "fpl_bps", "fpl_points"]
    # the FPL API sends xG and ICT values as text ("1.23"), so turn every stat into a number
    for c in list(STATS.values()) + ["appearances", "fpl_price_end"]:
        if c in s:
            s[c] = pd.to_numeric(s[c], errors="coerce")
    for c in counts:
        if c in s:
            s[c] = s[c].round().astype("Int64")
    order = ["player_id", "season", "team_name", "appearances"] + list(STATS.values()) + ["fpl_price_end"]
    return s[[c for c in order if c in s]].astype({"player_id": int})


def build_values(players, vals):
    vals = vals[vals["market_value_in_eur"].gt(0) & vals["date"].notna()]
    v = vals.merge(players[["player_id", "tm_player_id"]], left_on="player_id", right_on="tm_player_id",
                   suffixes=("_tm", ""))
    v = v.rename(columns={"date": "value_date", "market_value_in_eur": "market_value_eur"})
    return v.groupby(["player_id", "value_date"], as_index=False)["market_value_eur"].max()


# one value per season: the last valuation on or before 30 June at the end of that season
def add_end_of_season_value(stats, values):
    v = values.copy()
    v["value_date"] = pd.to_datetime(v["value_date"])
    out = []
    # the current season has no end-of-season value yet
    for season in [s for s in stats["season"].unique() if s != CURRENT_SEASON]:
        end = pd.Timestamp(f"20{season[-2:]}-06-30")
        last = v[v["value_date"] <= end].sort_values("value_date").groupby("player_id").last()
        out.append(last.assign(season=season)[["season", "market_value_eur", "value_date"]].reset_index())
    eos = pd.concat(out).rename(columns={"market_value_eur": "market_value_end_of_season_eur",
                                         "value_date": "market_value_date"})
    # a value from over a year before the season ended is too old to describe that season
    eos = eos[eos["market_value_date"] >= eos["season"].map(lambda s: pd.Timestamp(f"20{s[-2:]}-06-30") - pd.Timedelta(days=365))]
    eos["market_value_date"] = eos["market_value_date"].dt.date
    return stats.merge(eos, on=["player_id", "season"], how="left")


def checks(players, stats, values, raw_fpl):
    print(f"players: {len(players)} rows, {players['player_id'].is_unique and 'ids unique'}")
    print(players["match_method"].value_counts().to_string())
    print(f"Transfermarkt id used twice: {players['tm_player_id'].dropna().duplicated().sum()}")

    dup = stats.duplicated(["player_id", "season", "team_name"]).sum()
    print(f"\nplayer_season_stats: {len(stats)} rows, duplicate player-season-club rows: {dup}, "
          f"rows without a club: {stats['team_name'].isna().sum()}")

    # minutes must add up to the FPL season totals
    fpl_min = raw_fpl[raw_fpl["position"].notna()].groupby("season")["minutes"].sum()
    ours = stats.groupby("season").agg(rows=("player_id", "size"), minutes=("minutes", "sum"),
                                       with_value=("market_value_end_of_season_eur", lambda s: s.notna().sum()))
    ours["fpl_minutes"] = fpl_min
    played = stats[stats["minutes"] >= 450].groupby("season")["market_value_end_of_season_eur"]
    ours["value_for_450+_min_%"] = (100 * played.apply(lambda s: s.notna().mean())).round(1)
    print(ours.to_string())

    movers = stats.groupby(["player_id", "season"]).size()
    print(f"\nPlayer-seasons split over 2 clubs (mid-season moves): {(movers > 1).sum()}")
    print(f"Mapped prices: {len(values)} rows, from {values['value_date'].min()} to {values['value_date'].max()}")

    top = stats[stats["season"] == "2025-26"].merge(players[["player_id", "player_name", "tm_name"]], on="player_id")
    print("\nHighest 2025-26 end-of-season values:")
    print(top.sort_values("market_value_end_of_season_eur", ascending=False)
          [["player_name", "team_name", "minutes", "goals", "market_value_end_of_season_eur"]].head(8).to_string(index=False))


def upsert_players(table, conn, keys, rows):
    stmt = insert(table.table).values([dict(zip(keys, row)) for row in rows])
    changes = {k: stmt.excluded[k] for k in keys if k not in ("player_id", "fpl_code")}
    return conn.execute(stmt.on_conflict_do_update(index_elements=["fpl_code"], set_=changes)).rowcount


def publish(conn, players, stats, values):
    if stats.empty or values.empty:
        raise ValueError("Refusing to publish empty player stats or prices")
    for name, frame, key in [
        ("players", players, ["player_id"]),
        ("player_season_stats", stats, ["player_id", "season", "team_name"]),
    ]:
        frame.head(0).to_sql(name, conn, if_exists="append", index=False)
        if not inspect(conn).get_pk_constraint(name)["constrained_columns"]:
            conn.execute(text(f"ALTER TABLE {name} ADD PRIMARY KEY ({', '.join(key)})"))
    conn.execute(text("ALTER TABLE players ALTER COLUMN fpl_code SET NOT NULL"))
    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS players_fpl_code_key ON players (fpl_code)"))
    players.to_sql("players", conn, if_exists="append", method=upsert_players, chunksize=500, index=False)
    # Preserve profiles and history for codes absent from this feed.
    conn.execute(text("DELETE FROM player_season_stats WHERE player_id = ANY(:ids)"),
                 {"ids": players["player_id"].tolist()})
    stats.to_sql("player_season_stats", conn, if_exists="append", index=False)
    fk = "player_season_stats_player_fk"
    if not any(k["name"] == fk for k in inspect(conn).get_foreign_keys("player_season_stats")):
        conn.execute(text(f"ALTER TABLE player_season_stats ADD CONSTRAINT {fk} "
                          "FOREIGN KEY (player_id) REFERENCES players(player_id)"))


def rebuild(conn, dry_run=False):
    if not dry_run:
        # Serialize allocation, including the first build when the table doesn't exist yet.
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('fotgenie.players'))"))
    if inspect(conn).has_table("players"):
        if not dry_run:
            conn.execute(text("LOCK TABLE players IN SHARE ROW EXCLUSIVE MODE"))
        existing = pd.read_sql("SELECT player_id, fpl_code FROM players", conn)
    else:
        existing = pd.DataFrame(columns=["player_id", "fpl_code"])
    raw_fpl = pd.read_sql("SELECT * FROM raw_fpl_players", conn)
    gws = pd.read_sql("SELECT * FROM raw_fpl_gameweeks", conn)
    if inspect(conn).has_table("player_identity_links"):
        matches = pd.read_sql("""SELECT fpl_code, tm_player_id, match_method
                                 FROM player_identity_links WHERE status = 'accepted'""", conn)
    else:
        # Allow a standalone rebuild on a database that has not yet migrated.
        matches = pd.read_sql("SELECT fpl_code, tm_player_id, match_method FROM player_matches", conn)
    tm = pd.read_sql("SELECT * FROM raw_tm_players", conn)
    vals = pd.read_sql("SELECT * FROM raw_tm_valuations", conn)
    teams = pd.read_sql("SELECT * FROM teams", conn)
    players = build_players(raw_fpl, matches, tm, existing)
    values = build_values(players, vals)
    stats = add_end_of_season_value(build_season_stats(raw_fpl, gws, players, teams), values)
    checks(players, stats, values, raw_fpl)
    if not dry_run:
        publish(conn, players, stats, values)
        print(f"\nProcessed {len(players)} players, {len(stats)} season rows and {len(values)} prices")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="build and check without writing to the database")
    args = parser.parse_args()

    with engine().begin() as conn:
        rebuild(conn, args.dry_run)


if __name__ == "__main__":
    main()
