"""Read-only diagnostics for published valuation runs. Never fits models or writes database rows."""
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]
STAGES = ("Autumn", "Winter", "Spring", "Season end")
# Exclusive ends of the four monitoring windows, relative to the start year.
ENDS = ((0, 12, 1), (1, 3, 1), (1, 5, 20), (1, 8, 1))
DRAWS = 5000


def maturity(n):
    if n < 30:
        return "insufficient"
    return "provisional" if n < 100 else "established"


def read_source(db):
    # Backtests save the player's most recent club and omit prior dates. Reconstruct
    # both from events strictly before each prediction instead of using today's club.
    sys.path.insert(0, str(ROOT / "src/players"))
    try:
        from Load_sportmonks import team_map
    finally:
        sys.path.pop(0)
    with db.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        run = conn.exec_driver_sql("SELECT max(run_at) FROM player_value_predictions").scalar_one()
        if run is None:
            raise ValueError("No saved valuation run")

        def read(sql):
            return pd.read_sql(text(sql), conn, params={"run": run})

        metrics = read("SELECT as_of, label_gate, labels_on FROM player_value_model_runs WHERE run_at=:run LIMIT 1")
        live = read("""SELECT player_id, season, price_date, as_of, price_eur, minutes, performance_label
                       FROM player_value_predictions WHERE run_at=:run AND kind='current'""")
        data = read("""
            SELECT v.player_id, v.season, v.as_of, v.window, v.age, v.position_group, v.minutes,
                   v.price_eur, v.forecast_eur, v.performance_eur, v.performance_low_eur,
                   v.performance_high_eur, v.actual_eur, v.published, v.performance_label,
                   prior.date AS prior_date, prior.market_value_in_eur AS reference_price,
                   EXISTS (SELECT 1 FROM raw_tm_transfers t WHERE t.player_id=p.tm_player_id
                           AND t.transfer_date >= v.as_of - 180 AND t.transfer_date < v.as_of
                           AND t.from_club_id <> t.to_club_id)
                   OR EXISTS (SELECT 1 FROM sportmonks_transfers t JOIN sportmonks_players sp
                              ON sp.sportmonks_player_id=t.player WHERE sp.player_id=v.player_id
                              AND t.date >= v.as_of - 180 AND t.date < v.as_of AND t.src <> t.dst) AS moved
            FROM player_value_predictions v JOIN players p USING (player_id)
            LEFT JOIN LATERAL (
                SELECT date, market_value_in_eur FROM raw_tm_valuations
                WHERE player_id=p.tm_player_id AND date < v.as_of AND market_value_in_eur > 0
                ORDER BY date DESC LIMIT 1
            ) prior ON TRUE
            WHERE v.run_at=:run AND v.kind='backtest' AND v.minutes>=450 AND v.price_eur>0
            ORDER BY v.as_of, v.player_id
        """)
        games = read("""SELECT DISTINCT player_id, season, team,
                        (kickoff_utc::timestamptz AT TIME ZONE 'Europe/London')::date AS played
                        FROM sportmonks_player_matches WHERE league='Premier League'
                        AND minutes_played>0 AND player_id IS NOT NULL""")
        teams = read("SELECT DISTINCT season, home_team FROM matches").groupby("season").home_team.agg(set)
    games["club"] = games.team.map(team_map(set(games.team)))
    games["played"] = pd.to_datetime(games.played)
    games["player_id"] = games.player_id.astype(int)
    data["as_of"] = pd.to_datetime(data.as_of)
    data = pd.merge_asof(data, games.sort_values("played"), left_on="as_of", right_on="played",
                         by=["season", "player_id"], allow_exact_matches=False)
    previous = {year: teams[prev] for prev, year in zip(teams.index, teams.index[1:])}
    if any(c not in teams[y] for c, y in zip(data.club, data.season)):
        raise ValueError("Missing or inconsistent historical club")
    data["promoted"] = [club not in previous[y] for club, y in zip(data.club, data.season)]
    return run, metrics.iloc[0], live, data


def prepare(data):
    d = data.copy()
    for col in ("as_of", "published", "prior_date"):
        d[col] = pd.to_datetime(d[col])
    if d.duplicated(["player_id", "as_of"]).any():
        raise ValueError("Duplicate player-date")
    # Historical imports can revise a prior. Do not infer its age from a different price.
    valid = d.price_eur.eq(d.reference_price) & d.prior_date.lt(d.as_of)
    d["days_old"] = (d.as_of - d.prior_date).dt.days.where(valid)
    d["freshness"] = pd.cut(d.days_old, [0, 90, 180, np.inf],
                            labels=["1-90", "91-180", "181+"]).astype("object").fillna("unknown")
    d["price_band"] = pd.cut(d.price_eur / 1e6, [0, 5, 15, 40, np.inf],
                             labels=["<=5m", "5-15m", "15-40m", ">40m"])
    d["age_band"] = pd.cut(d.age, [0, 21, 25, 29, np.inf], labels=["<=21", "21-25", "25-29", ">29"])
    d["minutes_band"] = pd.cut(d.minutes, [449, 899, 1799, np.inf], labels=["450-899", "900-1799", "1800+"])
    d["under"] = d.performance_low_eur.gt(d.price_eur)
    d["over"] = d.performance_high_eur.lt(d.price_eur)
    d["rise"] = d.actual_eur.gt(d.price_eur)
    d["fall"] = d.actual_eur.lt(d.price_eur)
    d["bias"] = 100 * (d.performance_eur / d.actual_eur - 1)
    d["covered"] = d.actual_eur.between(d.performance_low_eur, d.performance_high_eur)
    return d


def resolved(d, cutoff):
    valid = (d.actual_eur.gt(0) & d.published.ge(d.as_of) & d.published.lt(cutoff)
             & d.published.lt(d.as_of + pd.Timedelta(days=200)))
    return d[valid]


def interval(players, values):
    # Resample whole players. Each selected cluster contributes all its forecast dates.
    groups = pd.DataFrame({"id": np.asarray(players), "x": np.asarray(values)}).groupby("id").x.agg(["sum", "size"])
    if len(groups) < 2 or pd.Series(values).nunique() < 2:
        return np.nan, np.nan
    rng = np.random.default_rng(1701)
    draws = rng.integers(len(groups), size=(DRAWS, len(groups)))
    means = groups["sum"].to_numpy()[draws].sum(axis=1) / groups["size"].to_numpy()[draws].sum(axis=1)
    return np.quantile(100 * means, [.025, .975])


def summary(g, intervals=False):
    labelled = g[g.under | g.over]
    hits = (labelled.under & labelled.rise) | (labelled.over & labelled.fall)
    row = dict(rows=len(g), players=g.player_id.nunique(), labels=len(labelled),
               labelled_players=labelled.player_id.nunique(), status=maturity(len(labelled)),
               under=int(g.under.sum()), over=int(g.over.sum()), under_pct=100 * labelled.under.mean(),
               accuracy_pct=100 * hits.mean(), coverage_pct=100 * g.covered.mean(),
               median_bias_pct=g.bias.median(),
               worst_band_pct=g.groupby("price_band", observed=True).bias.median().abs().max(),
               forecast_mae_m=(g.forecast_eur - g.actual_eur).abs().mean() / 1e6,
               performance_mae_m=(g.performance_eur - g.actual_eur).abs().mean() / 1e6)
    if intervals:
        row["under_low"], row["under_high"] = interval(labelled.player_id, labelled.under)
        row["accuracy_low"], row["accuracy_high"] = interval(labelled.player_id, hits)
    return row

def at_stage(d, season, index, clock):
    """Compare each season at the same calendar cutoff, never past the next checkpoint."""
    year = int(season[:4])
    offset, month, day = ENDS[index]
    cutoff = min(pd.Timestamp(year + offset, month, day), clock)
    part = resolved(d[d.season.eq(season) & d.window.isin(STAGES[:index + 1])], cutoff)
    return cutoff, part


def earlier_stages(d, season, index, cutoff):
    records = []
    for past in sorted(d.loc[d.season < season, "season"].unique()):
        previous = cutoff - pd.DateOffset(years=int(season[:4]) - int(past[:4]))
        _, ref = at_stage(d, past, index, previous)
        # A delayed market update can leave the entire last checkpoint unresolved.
        # Report the gap, but don't treat autumn-only data as a winter reference.
        available = ref.window.eq(STAGES[index]).any()
        records.append(dict(season=season, stage=STAGES[index], reference=past, cutoff_exclusive=previous,
                            usable=available, **summary(ref)))
    return records


def monitoring(row):
    """Advisory signals only. Production release decisions stay in Value_players."""
    def check(value, low, high):
        if pd.isna(value):
            return "unavailable"
        return "pass" if low <= value <= high else "warning"

    return dict(balance_check=check(row["under_pct"], 40, 60),
                coverage_check=check(row["coverage_pct"], 75, 100),
                bias_check=check(row["worst_band_pct"], 0, 15))


def peers(g):
    """Match only within the observed checkpoint. Never sort or filter by subsequent price movement."""
    rows = []
    for _, group in g.groupby("as_of"):
        pool = group[~group.under & ~group.over]
        for r in group[group.under | group.over].itertuples():
            options = pool[pool.position_group.eq(r.position_group) & pool.player_id.ne(r.player_id)]
            age = (options.age - r.age).abs() / 4
            price = np.log2(options.price_eur / r.price_eur).abs()
            minutes = np.log2(options.minutes / r.minutes).abs()
            distance = (age + price + minutes).where((age <= 1) & (price <= 1) & (minutes <= 1))
            selected = options.assign(distance=distance).dropna(subset=["distance"]).sort_values(
                ["distance", "player_id"]).head(5)
            side = "under" if r.under else "over"
            rows.append(dict(player_id=r.player_id, as_of=r.as_of, side=side,
                             hit=r.rise if r.under else r.fall, peers=len(selected),
                             benchmark=selected["rise" if r.under else "fall"].mean(),
                             peer_ids=" ".join(map(str, selected.player_id))))
    return pd.DataFrame(rows, columns=["player_id", "as_of", "side", "hit", "peers", "benchmark", "peer_ids"])


def direction(g, matches, side):
    m = matches[matches.side.eq(side)]
    paired = m[m.peers.gt(0)]
    hit = m.hit.astype(float)
    low, high = interval(m.player_id, hit)
    return dict(side=side, labels=len(m), players=m.player_id.nunique(), status=maturity(len(m)),
                correct=int(hit.sum()), accuracy_pct=100 * hit.mean(), low=low, high=high,
                population_pct=100 * g["rise" if side == "under" else "fall"].mean(),
                matched=len(paired), matched_players=paired.player_id.nunique(),
                matched_accuracy_pct=100 * paired.hit.astype(float).mean(),
                peer_pct=100 * paired.benchmark.astype(float).mean(),
                lift_pp=100 * (paired.hit.astype(float) - paired.benchmark.astype(float)).mean())


def evaluate_stages(data, clock):
    stages, history, directions, details = [], [], [], []
    for season in sorted(data.season.unique()):
        for index, stage in enumerate(STAGES):
            season_rows = data[data.season.eq(season) & data.window.eq(stage)]
            if season_rows.empty or season_rows.as_of.min() >= clock:
                continue
            cutoff, part = at_stage(data, season, index, clock)
            references = earlier_stages(data, season, index, cutoff)
            history.extend(references)
            shares = [r["under_pct"] for r in references if r["usable"] and pd.notna(r["under_pct"])]
            mean = np.mean(shares) if shares else np.nan
            row = summary(part, intervals=True)
            stages.append(dict(season=season, stage=stage, cutoff_exclusive=cutoff,
                               stage_rows=int(part.window.eq(stage).sum()), prior_seasons=len(shares),
                               prior_mean_pct=mean, deviation_pp=row["under_pct"] - mean,
                               **monitoring(row), **row))
            # A single player can appear in several checkpoints of this cumulative view.
            m = peers(part)
            for side in ["under", "over"]:
                directions.append(dict(season=season, stage=stage, **direction(part, m, side)))
            if not m.empty:
                details.append(m.assign(season=season, stage=stage))
    return {"checkpoints": pd.DataFrame(stages), "earlier_seasons": pd.DataFrame(history),
            "direction": pd.DataFrame(directions), "peer_matches": pd.concat(details, ignore_index=True)
            if details else pd.DataFrame()}


def diagnostics(db, output):
    stamp, metrics, live, raw = read_source(db)
    clock = pd.Timestamp(metrics.as_of)
    if live.empty or not live.as_of.eq(metrics.as_of).all():
        raise ValueError("Run dates disagree")
    current = live.season.max()
    data = prepare(raw)
    scored = resolved(data, clock)
    tables = evaluate_stages(data, clock)
    release = pd.DataFrame(json.loads(metrics.label_gate))
    for record in release.itertuples():
        actual = summary(scored[scored.season.eq(record.season)])
        if (actual["under"], actual["over"]) != (record.above, record.below):
            raise ValueError(f"Stored label counts differ for {record.season}")
    release["completed"] = release.season.lt(current)
    completed = release[release.completed]
    if bool(metrics.labels_on) != (len(completed) > 0 and bool(completed.passes.all())):
        raise ValueError("Release status disagrees with stored checks")
    tables["release"] = release
    # Separate fully resolved retrospective slices from the reporting-date replay.
    slices = []
    for season, group in scored.groupby("season"):
        for window, g in group.groupby("window"):
            slices.append(dict(season=season, stage=window, group="all", value="all", **summary(g)))
            if window == "Winter":
                for field in ("age_band", "position_group", "price_band", "minutes_band",
                              "promoted", "moved", "freshness"):
                    for key, subset in g.groupby(field, observed=True):
                        slices.append(dict(season=season, stage=window, group=field, value=key, **summary(subset)))
    tables["windows"] = pd.DataFrame(slices)
    # Distinguish a December effect from a pattern common to regular starters all year.
    by_minutes = []
    for (season, window, regular), g in scored.groupby(
            ["season", "window", scored.minutes.ge(900)], observed=True):
        m = peers(g)
        by_minutes.append(dict(season=season, stage=window, minutes="900+" if regular else "450-899",
                               **summary(g), **{f"under_{key}": value for key, value in
                               direction(g, m, "under").items() if key in
                               ("matched", "matched_accuracy_pct", "peer_pct", "lift_pp")}))
    tables["minutes"] = pd.DataFrame(by_minutes)
    priced = live[live.minutes.ge(450) & live.price_eur.gt(0)]
    age = (clock - pd.to_datetime(priced.price_date)).dt.days
    tables["run"] = pd.DataFrame([dict(run_at=stamp, cutoff_exclusive=clock, season=current,
                                       live_players=len(live), priced_450=len(priced),
                                       stale=int(age.gt(180).sum()), unknown_dates=int(age.isna().sum()),
                                       live_under=int(live.performance_label.eq("above").sum()),
                                       live_over=int(live.performance_label.eq("below").sum()),
                                       labels_enabled=metrics.labels_on, bootstrap_draws=DRAWS)])
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(output / f"{name}.csv", index=False, float_format="%.4f")
    print(tables["run"].to_string(index=False))
    print(tables["checkpoints"].tail(4).to_string(index=False, float_format="%.2f"))
    print(tables["direction"].tail(2).round(2).to_string(index=False))
    print(f"Reports written to {output}")
    return tables
