"""Train from a frozen local snapshot. Writes only to a disposable DB and an ignored run folder."""
import argparse
from datetime import datetime, timezone
import importlib.metadata as metadata
import json
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src.pipeline import training_snapshot as snap
from src.pipeline.evaluate import compare, evaluate

sys.path[:0] = [str(snap.ROOT / "src" / group) for group in ("matches", "players")]
import Backtest_matches as bt
import Elo
import Predict_matches as pm
import Value_players as vp
import valuation_fees as fees
import valuation_models as vm
import valuation_hybrid as vh


def prepare(db, folder):
    matches = pd.read_sql("SELECT * FROM matches ORDER BY match_date, match_id", db)
    matches["match_date"] = pd.to_datetime(matches.match_date)
    seed = pd.read_csv(folder / "warmup.csv", parse_dates=["match_date"])
    if len(seed) != 3800 or seed.match_date.max() >= matches.match_date.min():
        raise ValueError("Incomplete or overlapping Elo warm-up")
    elo = Elo.build(pd.concat([seed, matches], ignore_index=True))
    elo = elo[elo.match_id > 0].reset_index(drop=True)
    saved = snap.read_json(folder / "elo-check.json.gz")
    np.testing.assert_allclose(elo.sort_values("match_id")[["match_id", "home_elo", "away_elo"]].values,
                               saved, atol=1e-8, rtol=0)
    with db.begin() as conn:
        elo.to_sql("elo_ratings", conn, index=False)
        pm.build_form(matches).to_sql("form_features", conn, index=False)
    print(f"Verified Elo and rebuilt form for {len(matches)} matches")


def match_run(db, history):
    pm.run(db)
    with db.begin() as c:
        c.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        current = snap.rows(c, "match_predictions")
        # Never score a newly generated forecast as an archived live prediction.
        c.exec_driver_sql("DELETE FROM match_predictions")
        if history:
            c.exec_driver_sql("INSERT INTO match_predictions SELECT * FROM "
                              "jsonb_populate_recordset(NULL::match_predictions, %s::jsonb)", (json.dumps(history),))
    bt.run(db)
    with db.connect() as c:
        c.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        return {snap.MATCH[0]: current, **{t: snap.rows(c, t) for t in snap.MATCH[1:]}}


def fee_run(db):
    data = fees.load(db)
    parts, alphas = [], {}
    for season in fees.TESTS:
        part, alphas[season] = fees.fold(data, season)
        parts.append(part)
    return pd.concat(parts, ignore_index=True), alphas


def records(frame):
    return json.loads(frame.to_json(orient="records", date_format="iso", double_precision=12))


def provenance():
    revision = None
    if (snap.ROOT / ".git").exists():
        try:
            revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                                      cwd=snap.ROOT).stdout.strip() or None
        except FileNotFoundError:
            pass
    sources = [*snap.ROOT.glob("src/*/*.py"), *snap.ROOT.glob("scripts/*.py")]
    return dict(revision=revision, python=platform.python_version(),
                sources={p.relative_to(snap.ROOT).as_posix(): snap.digest(p) for p in sorted(sources)},
                packages={line.split("==")[0]: metadata.version(line.split("==")[0])
                          for line in (snap.ROOT / "requirements-lock.txt").read_text().splitlines() if "==" in line})


def train(args):
    if not __debug__:
        raise RuntimeError("Run without Python -O to keep model checks enabled")
    folder = (args.snapshot or snap.DATA / "baseline").resolve()
    manifest = snap.validate(folder)
    reference = snap.read_json(folder / "reference.json.gz")
    stamp = datetime.now(timezone.utc)
    out = snap.DATA / "runs" / stamp.strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    print("Run", out)
    meta = dict(started=stamp.isoformat(), snapshot=snap.digest(folder / "manifest.json"),
                inputs=manifest["files"], evaluate_only=args.evaluate_only, **provenance())
    artifacts = {}
    with snap.isolated(folder) as db:
        prepare(db, folder)
        if args.all or args.matches:
            print("Training match forest and scoring historical fixtures")
            artifacts.update(match_run(db, reference["history"]))
            meta["matches"] = dict(features=pm.FEATURES, forest=pm.FOREST, elo_k=Elo.K,
                                   home=Elo.HOME_BONUS, summer=Elo.SUMMER_PULL, first_test=bt.FIRST_TEST)
        if args.all or args.valuations:
            print("Training valuation folds and live estimates")
            settings, scored = vp.run(db)
            with db.connect() as c:
                c.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
                artifacts.update({t: snap.rows(c, t) for t in snap.VALUE})
            meta["valuations"] = dict(A=vm.MARKET, B=vm.PERFORMANCE, categories=vm.GROUPS,
                                      alphas=vm.ALPHAS, depths=vm.DEPTHS, catboost=vm.CAT_PARAMS,
                                      bootstrap_seed=vh.BOOTSTRAP_SEED, members=vh.MEMBERS,
                                      weights=json.loads(artifacts[snap.VALUE[1]][0]["weights"]),
                                      tuning={f"{k}-{s}": v for (k, s), v in settings.items()})
            artifacts["members"] = records(scored)
        if args.all or args.fees:
            print("Training experimental transfer fee model")
            moves, alphas = fee_run(db)
            artifacts["fees"] = records(moves)
            meta["fees"] = dict(features=fees.NUMERIC, groups=fees.GROUPS, alphas=fees.ALPHAS,
                                tuning=alphas, scores=records(fees.scores(moves)))
    meta["finished"] = datetime.now(timezone.utc).isoformat()
    if not args.evaluate_only:
        snap.write_json(out / "outputs.json.gz", artifacts)
        meta["outputs_sha256"] = snap.digest(out / "outputs.json.gz")
    snap.write_json(out / "run.json", meta)
    evaluate(artifacts, reference, out)
    print("Completed", out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("all", "matches", "valuations", "fees"):
        mode.add_argument("--" + name, action="store_true")
    parser.add_argument("--evaluate-only", action="store_true", help="keep metrics only, no prediction bundle")
    parser.add_argument("--snapshot", type=Path)
    mode.add_argument("--compare", nargs=2, type=Path, metavar=("FIRST", "SECOND"),
                      help="compare two complete run folders without training")
    args = parser.parse_args()
    if args.compare:
        if args.evaluate_only or args.snapshot is not None:
            parser.error("--compare accepts only the two run folders")
        compare(*args.compare)
    else:
        train(args)


if __name__ == "__main__":
    main()
