# Match each FPL player (by FPL code) to a Transfermarkt player (by player_id).
# Evidence, strongest first: same date of birth, same club in the same season, similar name, same position.
# Original names are never changed; name_key is a cleaned copy used only for comparing.
# Saves one player_identity_links decision per FPL code, plus a review CSV.
# Data/Mappings/player_overrides.csv always wins over the automatic matching.

import argparse
import os
import re
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from rapidfuzz import fuzz
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from unidecode import unidecode

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
OVERRIDES_FILE = PROJECT_DIR / "Data" / "Mappings" / "player_overrides.csv"
REPORT_DIR = PROJECT_DIR / "Data" / "Reports"

# name score thresholds (0-100) for each tier; see the plan doc section 4.4
TIER1_NAME = 70   # same birth date + same club-season
TIER2_NAME = 85   # same birth date, club can differ
TIER3_NAME = 90   # no birth date in FPL: same club-season + very similar name
CLEAR_GAP = 10    # best candidate must beat the runner-up by this much

# The Transfermarkt data stops in June 2026, so players whose first season is this one or later are usually not in it.
# This marks where that data ends, so it doesn't move with the current season.
FIRST_WITHOUT_TM = "2026-27"

FPL_TO_TM_POSITION = {"GKP": "Goalkeeper", "DEF": "Defender", "MID": "Midfield", "FWD": "Attack"}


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


# cleaned copy for comparing only: "Martin Ødegaard" -> "martin odegaard", "N'Golo" -> "ngolo"
def name_key(name):
    if not isinstance(name, str) or not name.strip():
        return ""
    s = unidecode(name).lower()
    s = re.sub(r"['`.]", "", s)
    s = re.sub(r"[^a-z ]", " ", s)
    s = re.sub(r"\b(jr|junior|snr|sr)\b", " ", s)
    return " ".join(s.split())


# "2025-26" style season for a date, seasons run August to July
def season_of(d):
    d = pd.Timestamp(d)
    start = d.year if d.month >= 8 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def load_fpl(eng, teams):
    p = pd.read_sql("SELECT season, id, code, first_name, second_name, web_name, known_name, birth_date, "
                    "position, team_name, minutes FROM raw_fpl_players", eng)
    # 2024-25 also listed the 20 managers (element_type 5, no position); they are not players
    p = p[p["position"].notna()]
    fpl_to_team = {n.strip(): row.team_name for row in teams.itertuples() for n in row.fpl_names.split(";")}
    p["club"] = p["team_name"].map(fpl_to_team)

    # clubs from gameweeks too, so a mid-season move counts for both clubs
    gw = pd.read_sql("SELECT DISTINCT season, element AS id, team FROM raw_fpl_gameweeks", eng)
    gw["club"] = gw["team"].map(fpl_to_team)
    gw = gw.merge(p[["season", "id", "code"]], on=["season", "id"])
    club_seasons = pd.concat([p[["code", "season", "club"]], gw[["code", "season", "club"]]]).dropna().drop_duplicates()

    p["full_name"] = (p["first_name"].fillna("") + " " + p["second_name"].fillna("")).str.strip()
    latest = p.sort_values("season").groupby("code").last()
    people = pd.DataFrame({
        "fpl_code": latest.index,
        "full_name": latest["full_name"].values,
        "web_name": latest["web_name"].values,
        "known_name": latest["known_name"].values,
        "position": p.groupby("code")["position"].agg(lambda s: s.mode().iloc[0]).reindex(latest.index).values,
        "birth_date": p.groupby("code")["birth_date"].first().reindex(latest.index).values,
        "minutes": p.groupby("code")["minutes"].sum().reindex(latest.index).values,
        "seasons": p.groupby("code")["season"].agg(lambda s: ", ".join(sorted(s))).reindex(latest.index).values,
    })
    people["birth_date"] = pd.to_datetime(people["birth_date"])
    cs = club_seasons.groupby("code").apply(lambda g: set(zip(g["season"], g["club"])), include_groups=False)
    people["club_seasons"] = people["fpl_code"].map(cs).apply(lambda v: v if isinstance(v, set) else set())
    return people, p


def load_tm(eng, teams):
    t = pd.read_sql("SELECT player_id, name, first_name, last_name, date_of_birth, position FROM raw_tm_players", eng)
    t["date_of_birth"] = pd.to_datetime(t["date_of_birth"])
    tm_to_team = dict(zip(teams["tm_club_id"], teams["team_name"]))

    # where a player was each season: Premier League appearances (exact) ...
    apps = pd.read_sql("SELECT DISTINCT player_id, season, player_club_id AS club_id FROM raw_tm_appearances", eng)
    # ... plus valuations while at a Premier League club (squad players who never played) ...
    vals = pd.read_sql("SELECT player_id, date, current_club_id AS club_id FROM raw_tm_valuations", eng)
    vals["season"] = vals["date"].map(season_of)
    # ... plus transfers into a Premier League club (the most recent moves)
    tr = pd.read_sql("SELECT player_id, transfer_season, to_club_id AS club_id FROM raw_tm_transfers", eng)
    # "25/26" -> "2025-26"; "99/00" is 1999-00
    tr["season"] = tr["transfer_season"].map(
        lambda s: f"{'19' if int(s[:2]) > 50 else '20'}{s[:2]}-{s[3:]}" if isinstance(s, str) and len(s) == 5 else None)

    cs = pd.concat([apps[["player_id", "season", "club_id"]], vals[["player_id", "season", "club_id"]],
                    tr[["player_id", "season", "club_id"]]])
    cs["club"] = cs["club_id"].map(tm_to_team)
    cs = cs.dropna(subset=["club", "season"]).drop_duplicates(["player_id", "season", "club"])
    by_player = cs.groupby("player_id").apply(lambda g: set(zip(g["season"], g["club"])), include_groups=False)
    t["club_seasons"] = t["player_id"].map(by_player).apply(lambda v: v if isinstance(v, set) else set())
    return t


def name_score(fpl, tm):
    full = name_key(fpl["full_name"])
    tm_full = name_key(tm["name"])
    # surname alone is not compared: brothers (Timber, Nmecha, Benteke) share it
    scores = [fuzz.token_set_ratio(full, tm_full),
              fuzz.token_set_ratio(full, name_key(f"{tm['first_name'] or ''} {tm['last_name'] or ''}")),
              # short names like "Zanka" or "Fabri" that Transfermarkt uses as the whole name
              fuzz.ratio(name_key(fpl["web_name"]), tm_full)]
    if isinstance(fpl["known_name"], str) and fpl["known_name"].strip():
        scores.append(fuzz.token_set_ratio(name_key(fpl["known_name"]), tm_full))
    return max(scores)


# a birth date that is one day off or has day and month swapped is probably a typo, worth a human look
def near_dob(a, b):
    if pd.isna(a) or pd.isna(b) or a == b:
        return False
    swapped = a.year == b.year and a.month == b.day and a.day == b.month
    return swapped or abs((a - b).days) == 1


def position_ok(fpl_pos, tm_pos):
    # goalkeepers must agree; outfield players often move between lines, so only flag those
    return (fpl_pos == "GKP") == (tm_pos == "Goalkeeper")


def score_candidates(fpl, tm):
    by_dob = tm.groupby("date_of_birth").groups
    by_cs = {}
    for idx, cs in zip(tm.index, tm["club_seasons"]):
        for key in cs:
            by_cs.setdefault(key, set()).add(idx)

    rows = []
    for f in fpl.itertuples(index=False):
        f = f._asdict()
        cands = set()
        if pd.notna(f["birth_date"]):
            cands |= set(by_dob.get(f["birth_date"], []))
            # near-miss birth dates, so typos reach the review list
            for delta in (-1, 1):
                cands |= set(by_dob.get(f["birth_date"] + pd.Timedelta(days=delta), []))
        for key in f["club_seasons"]:
            cands |= by_cs.get(key, set())

        for idx in cands:
            t = tm.loc[idx]
            shared = len(f["club_seasons"] & t["club_seasons"])
            dob_match = pd.notna(f["birth_date"]) and f["birth_date"] == t["date_of_birth"]
            rows.append({
                "fpl_code": f["fpl_code"],
                "tm_player_id": t["player_id"],
                "name_score": name_score(f, t),
                "shared_club_seasons": shared,
                "dob_match": dob_match,
                "dob_near_miss": near_dob(f["birth_date"], t["date_of_birth"]),
                "fpl_has_dob": pd.notna(f["birth_date"]),
                "position_ok": position_ok(f["position"], t["position"]),
                "position_same": FPL_TO_TM_POSITION.get(f["position"]) == t["position"],
            })
    return pd.DataFrame(rows)


def tier(c):
    if c["dob_match"] and c["shared_club_seasons"] >= 1 and c["name_score"] >= TIER1_NAME:
        return 1
    if c["dob_match"] and c["name_score"] >= TIER2_NAME:
        return 2
    if (not c["fpl_has_dob"] and c["shared_club_seasons"] >= 1 and c["name_score"] >= TIER3_NAME
            and c["position_ok"]):
        return 3
    return None


def decide(fpl, cands, overrides):
    # seasons is "2025-26, 2026-27", oldest first
    new_reason = {code: f"new in {s[:7]}, not in the Transfermarkt data"
                  for code, s in zip(fpl["fpl_code"], fpl["seasons"]) if s[:7] >= FIRST_WITHOUT_TM}
    cands = cands.copy()
    cands["tier"] = cands.apply(tier, axis=1)
    forced = overrides[overrides["action"] == "match"]
    never = set(zip(overrides.loc[overrides["action"] == "never_match", "fpl_code"],
                    overrides.loc[overrides["action"] == "never_match", "tm_player_id"]))
    cands = cands[[(a, b) not in never for a, b in zip(cands["fpl_code"], cands["tm_player_id"])]]

    accepted, review = [], []
    for code, g in cands.groupby("fpl_code"):
        if code in set(forced["fpl_code"]):
            continue
        ok = g[g["tier"].notna()].sort_values(["tier", "name_score"], ascending=[True, False])
        if ok.empty:
            if (g["dob_near_miss"] & (g["name_score"] >= TIER1_NAME)).any():
                reason = "birth date near-miss"
            elif code in new_reason:
                reason = new_reason[code]
            else:
                reason = "no candidate passed a tier"
            review.append((code, reason))
            continue
        best = ok.iloc[0]
        same_tier = ok[ok["tier"] == best["tier"]]
        if len(same_tier) > 1 and best["name_score"] - same_tier.iloc[1]["name_score"] < CLEAR_GAP:
            review.append((code, "two candidates too close"))
            continue
        # tier 3 has no birth date to lean on, so insist on a single candidate
        if best["tier"] == 3 and len(g[(g["shared_club_seasons"] >= 1) & (g["name_score"] >= TIER3_NAME)]) > 1:
            review.append((code, "no birth date and several similar names at the club"))
            continue
        accepted.append({**best.to_dict(), "match_method": f"tier{int(best['tier'])}"})

    accepted = pd.DataFrame(accepted)
    for row in forced.itertuples():
        accepted = pd.concat([accepted, pd.DataFrame([{"fpl_code": row.fpl_code, "tm_player_id": row.tm_player_id,
                                                       "match_method": "manual override"}])], ignore_index=True)

    # one person can't be two people: a Transfermarkt id used twice sends the automatic ones to review
    used_by_override = set(forced["tm_player_id"])
    dup = (accepted["tm_player_id"].duplicated(keep=False) | accepted["tm_player_id"].isin(used_by_override)) \
        & (accepted["match_method"] != "manual override")
    for code in accepted.loc[dup, "fpl_code"]:
        review.append((code, "same Transfermarkt player matched to two FPL players"))
    accepted = accepted[~dup]

    no_cands = set(fpl["fpl_code"]) - set(cands["fpl_code"]) - set(accepted["fpl_code"]) - {c for c, _ in review}
    for code in no_cands:
        review.append((code, new_reason.get(code) or "no Transfermarkt player with this birth date or club-season"))
    review = pd.DataFrame(review, columns=["fpl_code", "reason"]).drop_duplicates("fpl_code")
    return accepted, review, cands


def review_table(review, fpl, tm, cands):
    out = review.merge(fpl[["fpl_code", "full_name", "web_name", "birth_date", "position", "minutes", "seasons"]],
                       on="fpl_code", how="left")
    # Equal scores can straddle the three-candidate cutoff. Use the provider ID
    # to make the shortlist independent of database and Python set iteration order.
    top = (cands.sort_values(["name_score", "tm_player_id"], ascending=[False, True])
           .groupby("fpl_code").head(3)
           .merge(tm[["player_id", "name", "date_of_birth", "position"]], left_on="tm_player_id", right_on="player_id"))
    # a missing birth date or position must not blank the whole note
    top["candidate"] = (top["name"] + " (id " + top["tm_player_id"].astype(str) + ", born "
                        + top["date_of_birth"].dt.strftime("%Y-%m-%d").fillna("unknown") + ", " + top["position"].fillna("position unknown")
                        + ", name " + top["name_score"].round().astype(int).astype(str)
                        + ", shared club-seasons " + top["shared_club_seasons"].astype(str) + ")")
    top = top.groupby("fpl_code")["candidate"].agg(" | ".join)
    out["top_candidates"] = out["fpl_code"].map(top).fillna("")
    out["birth_date"] = out["birth_date"].dt.date
    return out.sort_values("minutes", ascending=False)


def report(fpl, raw_fpl, accepted, review, tm):
    matched = set(accepted["fpl_code"])
    raw = raw_fpl[raw_fpl["minutes"] > 0].copy()
    raw["matched"] = raw["code"].isin(matched)
    print("\nCoverage of FPL players who played (per season):")
    cov = raw.groupby("season").agg(played=("code", "size"), matched=("matched", "sum"))
    big = raw[raw["minutes"] >= 450].groupby("season").agg(played_450=("code", "size"), matched_450=("matched", "sum"))
    cov = cov.join(big)
    cov["matched_%"] = (100 * cov["matched"] / cov["played"]).round(1)
    cov["matched_450_%"] = (100 * cov["matched_450"] / cov["played_450"]).round(1)
    print(cov.to_string())

    print("\nHow matches were made:")
    print(accepted["match_method"].value_counts().to_string())
    print("\nWhy players went to review:")
    print(review["reason"].value_counts().to_string())

    # cross-checks on accepted links
    a = accepted.merge(fpl[["fpl_code", "birth_date"]], on="fpl_code").merge(
        tm[["player_id", "date_of_birth"]], left_on="tm_player_id", right_on="player_id")
    dob_diff = a[a["birth_date"].notna() & (a["birth_date"] != a["date_of_birth"])]
    print(f"\nAccepted links where birth dates disagree: {len(dob_diff)}")
    if "position_same" in accepted:
        print(f"Accepted links where position group differs (normal for some players): "
              f"{(accepted['position_same'] == False).sum()}")


def spot_check(accepted, fpl, tm, n=30):
    a = accepted.merge(fpl[["fpl_code", "full_name", "birth_date", "position"]], on="fpl_code").merge(
        tm[["player_id", "name", "date_of_birth", "position"]], left_on="tm_player_id", right_on="player_id",
        suffixes=("_fpl", "_tm"))
    cols = ["full_name", "name", "birth_date", "date_of_birth", "position_fpl", "position_tm", "match_method", "name_score"]
    tricky = a[a["full_name"].str.contains("Gabriel|Emerson|Bruno|Son|Raya|Ødegaard|João Pedro", na=False)]
    print("\nTricky names:")
    print(tricky[cols].to_string(index=False))
    print(f"\n{n} random matches to eyeball:")
    print(a.sample(n, random_state=1)[cols].to_string(index=False))


ACCEPTED = ["fpl_code", "tm_player_id", "match_method", "name_score", "shared_club_seasons",
            "dob_match", "position_same"]
REVIEW = ["fpl_code", "reason", "full_name", "web_name", "birth_date", "position",
          "minutes", "seasons", "top_candidates"]
CREATE_LINKS = """
CREATE TABLE IF NOT EXISTS public.player_identity_links (
    fpl_code bigint PRIMARY KEY,
    status text NOT NULL,
    tm_player_id bigint UNIQUE,
    match_method text,
    name_score double precision,
    shared_club_seasons double precision,
    dob_match boolean,
    position_same boolean,
    reason text,
    full_name text,
    web_name text,
    birth_date date,
    position text,
    minutes bigint,
    seasons text,
    top_candidates text,
    CHECK ((status = 'accepted' AND tm_player_id IS NOT NULL AND match_method IS NOT NULL AND reason IS NULL)
        OR (status = 'review' AND tm_player_id IS NULL AND match_method IS NULL AND reason IS NOT NULL))
)
"""


def save_decisions(conn, codes, accepted, review):
    expected = set(codes)
    if not expected or len(accepted) + len(review) != len(expected) or (
        set(accepted.fpl_code) | set(review.fpl_code) != expected
    ):
        raise ValueError("Expected one decision per FPL code")
    conn.exec_driver_sql(CREATE_LINKS)
    conn.exec_driver_sql("LOCK TABLE public.player_identity_links IN SHARE ROW EXCLUSIVE MODE")
    previous = set(conn.exec_driver_sql("SELECT fpl_code FROM public.player_identity_links").scalars())
    if previous - expected:
        raise ValueError(f"Incomplete player feed would remove {len(previous - expected)} decisions")
    conn.exec_driver_sql("DELETE FROM public.player_identity_links")
    for status, frame, columns in [("accepted", accepted, ACCEPTED), ("review", review, REVIEW)]:
        frame.reindex(columns=columns).assign(status=status).to_sql(
            "player_identity_links", conn, schema="public", if_exists="append", index=False)


def main():
    # names outside the Windows code page must not stop a run whose output is piped or logged
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="match and report without writing to the database")
    args = parser.parse_args()

    eng = engine()
    teams = pd.read_sql("SELECT * FROM teams", eng)
    fpl, raw_fpl = load_fpl(eng, teams)
    tm = load_tm(eng, teams)
    print(f"FPL people: {len(fpl)}, Transfermarkt people: {len(tm)}")

    # duplicates inside a source: same cleaned name and birth date under two ids
    for label, df, nm, dob in [("FPL", fpl, "full_name", "birth_date"), ("Transfermarkt", tm, "name", "date_of_birth")]:
        k = df.assign(k=df[nm].map(name_key))
        d = k[k[dob].notna() & k.duplicated(["k", dob], keep=False)]
        print(f"Possible duplicate people in {label}: {len(d)}")
        if len(d):
            print(d[[nm, dob]].to_string(index=False))

    # stop rather than run without the manual fixes if the file has been moved
    if not OVERRIDES_FILE.exists():
        raise SystemExit(f"Overrides file not found: {OVERRIDES_FILE}")
    overrides = pd.read_csv(OVERRIDES_FILE)

    cands = score_candidates(fpl, tm)
    accepted, review, cands = decide(fpl, cands, overrides)
    review_out = review_table(review, fpl, tm, cands)

    report(fpl, raw_fpl, accepted, review, tm)
    spot_check(accepted, fpl, tm)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    review_out.to_csv(REPORT_DIR / "player_match_review.csv", index=False, encoding="utf-8-sig")
    print(f"\nReview list: {len(review_out)} players -> {REPORT_DIR / 'player_match_review.csv'}")

    if not args.dry_run:
        with eng.begin() as conn:
            save_decisions(conn, fpl.fpl_code, accepted, review_out)
        print(f"Saved {len(accepted)} accepted and {len(review_out)} review decisions to player_identity_links")


if __name__ == "__main__":
    main()
