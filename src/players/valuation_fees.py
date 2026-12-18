# Model D (hybrid valuation plan, Phase 5): the likely fee if a player moved, as a ratio of his market value.
# Trained on paid moves in raw_tm_transfers (Transfermarkt records the player's value at the time of each move).
# Free transfers and unknown fees aren't modelled; their counts are printed. Folds by transfer season: tune on the
# season before the test season, train on the seasons before that.
# Run it to print the evaluation: .venv\Scripts\python src/players/valuation_fees.py

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sqlalchemy import text

import valuation_data as vd
from Build_player_seasons import engine

FIRST = "17/18"
TESTS = ["23/24", "24/25", "25/26"]
ALPHAS = [1, 10, 30, 100, 300, 1000]
NUMERIC = ["log_value", "age", "age_sq", "young", "older", "tenure_years", "to_elo", "from_elo"]
GROUPS = ["position", "window", "to_pl", "from_pl"]
COVER = 0.8


def load(db=None):
    with (db if db is not None else engine()).connect() as c:
        t = pd.read_sql(text("""
            SELECT t.player_id, t.player_name, t.transfer_date, t.transfer_season, t.from_club_id, t.to_club_id,
                   t.from_club_name, t.to_club_name, t.transfer_fee, t.market_value_in_eur, p.date_of_birth, p.position
            FROM raw_tm_transfers t LEFT JOIN raw_tm_players p USING (player_id)
        """), c)
        elo = pd.read_sql(text("""
            SELECT match_date AS day, home_team AS club, home_elo_after AS elo FROM elo_ratings
            UNION ALL SELECT match_date, away_team, away_elo_after FROM elo_ratings
        """), c)
    t["day"] = pd.to_datetime(t.transfer_date)
    elo["day"] = pd.to_datetime(elo.day)
    t = t.sort_values(["player_id", "day", "from_club_id", "to_club_id"])
    # time at the selling club: since he joined it (his previous move), missing for academy players
    t["joined"] = t.groupby("player_id").day.shift()
    t.loc[t.groupby("player_id").to_club_id.shift().ne(t.from_club_id), "joined"] = pd.NaT
    t["tenure_years"] = (t.day - t.joined).dt.days / 365.25

    print("Moves since 2017/18:", (t.transfer_season >= FIRST).sum(),
          "| paid with a value:", ((t.transfer_fee > 0) & (t.market_value_in_eur > 0) & (t.transfer_season >= FIRST)).sum(),
          "| free (fee 0):", ((t.transfer_fee == 0) & (t.transfer_season >= FIRST)).sum(),
          "| unknown fee:", (t.transfer_fee.isna() & (t.transfer_season >= FIRST)).sum())
    t = t[(t.transfer_fee > 0) & (t.market_value_in_eur > 0) & (t.transfer_season >= FIRST)].copy()

    teams = pd.read_csv(vd.PROJECT_DIR / "Data/Mappings/PL/teams.csv")
    pl = dict(zip(teams.tm_club_id, teams.matches_name))
    for side in ("to", "from"):
        club = t[side + "_club_id"].map(pl)
        t[side + "_pl"] = club.notna().map({True: "PL", False: "other"})
        # Elo the day before the move; clubs outside the Premier League have none
        t[side + "_elo"] = [vd.club_elo(elo, day).get(c, np.nan) if isinstance(c, str) else np.nan
                            for c, day in zip(club, t.day)]
    t["age"] = (t.day - pd.to_datetime(t.date_of_birth)).dt.days / 365.25
    t["age_sq"], t["young"], t["older"] = (t.age - 25) ** 2, (21 - t.age).clip(lower=0), (t.age - 29).clip(lower=0)
    t["log_value"] = np.log(t.market_value_in_eur)
    t["window"] = np.where(t.day.dt.month.isin([12, 1, 2]), "January", "Summer")
    t["position"] = t.position.fillna("Unknown")
    t["ratio"] = t.transfer_fee / t.market_value_in_eur
    return t.reset_index(drop=True)


def design(train, others):
    num = train[NUMERIC].astype(float)
    mean, std = num.mean(), num.std()

    def encode(d):
        z = ((d[NUMERIC].astype(float) - mean) / std).clip(-6, 6)
        parts = [z.fillna(0), d[NUMERIC].isna().astype(float).add_prefix("missing_")]
        for g in GROUPS:
            parts.append(pd.get_dummies(d[g], dtype=float).reindex(columns=sorted(train[g].unique()), fill_value=0))
        return pd.concat(parts, axis=1).to_numpy()
    return encode(train), [encode(o) for o in others]


def age_band(d):
    return pd.cut(d.age, [0, 21, 25, 29, 99], labels=["≤21", "22-25", "26-29", "30+"])


def quantile(errors):
    n = len(errors)
    return np.quantile(errors, min(1, np.ceil(COVER * (n + 1)) / n), method="higher")


def fold(t, test_season):
    prev = TESTS[TESTS.index(test_season) - 1] if test_season != TESTS[0] else "22/23"
    test, tune = t[t.transfer_season == test_season], t[t.transfer_season == prev]
    train = t[t.transfer_season < prev]
    x_train, (x_tune, x_test) = design(train, [tune, test])
    y = np.log(train.ratio)
    fits = {a: Ridge(alpha=a).fit(x_train, y) for a in ALPHAS}
    miss = {a: np.median(np.abs(tune.market_value_in_eur * np.exp(m.predict(x_tune)) / tune.transfer_fee - 1))
            for a, m in fits.items()}
    best = min(miss, key=miss.get)
    out = test[["player_name", "transfer_season", "from_club_name", "to_club_name", "age", "market_value_in_eur",
                "transfer_fee"]].copy()
    out["D"] = test.market_value_in_eur * np.exp(fits[best].predict(x_test))
    # range from the tuning season's misses
    q = quantile(np.abs(np.log(tune.market_value_in_eur * np.exp(fits[best].predict(x_tune)) / tune.transfer_fee)))
    out["D_low"], out["D_high"] = out.D * np.exp(-q), out.D * np.exp(q)
    out["value"] = test.market_value_in_eur
    ratio = train.ratio.groupby(age_band(train), observed=True).median()
    out["age_ratio"] = test.market_value_in_eur * age_band(test).map(ratio).astype(float).fillna(train.ratio.median())
    return out, best


def scores(d):
    rows = []
    for season, p in d.groupby("transfer_season"):
        for c in ("value", "age_ratio", "D"):
            row = {"season": season, "method": c, "moves": len(p),
                   "median_pct_miss": np.median(np.abs(p[c] / p.transfer_fee - 1)) * 100,
                   "avg_miss_m": np.abs(p[c] - p.transfer_fee).mean() / 1e6}
            if c == "D":
                row["range_holds_pct"] = p.transfer_fee.between(p.D_low, p.D_high).mean() * 100
            rows.append(row)
    return pd.DataFrame(rows).round(2)


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    t = load()
    parts, alphas = [], {}
    for season in TESTS:
        out, alphas[season] = fold(t, season)
        parts.append(out)
    d = pd.concat(parts, ignore_index=True)
    s = scores(d)
    print(s.to_string(index=False))
    print("Tuned alpha:", alphas)
    m = s.pivot(index="season", columns="method", values="median_pct_miss")
    for base in ("value", "age_ratio"):
        gain = 1 - m.D / m[base]
        ok = gain.mean() >= .05 and (gain >= .05).sum() >= 2
        print(f"D beats {base}: average gain {gain.mean() * 100:.1f}%, seasons with 5%+: {(gain >= .05).sum()} -> "
              f"{'PASS' if ok else 'FAIL'}")
    print("\nFive 2025/26 moves:")
    print(d[d.transfer_season == "25/26"].nlargest(5, "transfer_fee")[
        ["player_name", "from_club_name", "to_club_name", "value", "transfer_fee", "D", "D_low", "D_high"]]
        .assign(**{c: lambda x, c=c: (x[c] / 1e6).round(1) for c in ["value", "transfer_fee", "D", "D_low", "D_high"]})
        .to_string(index=False))
