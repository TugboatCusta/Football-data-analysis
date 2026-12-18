"""Metrics on held-out rows only. All valuation errors are in millions of euros."""
from collections import Counter
import json
import math

import numpy as np
import pandas as pd

from src.pipeline import training_snapshot as snap


def matches(rows):
    result = []
    for (kind, season), frame in pd.DataFrame(rows).groupby(["kind", "season"]):
        for name in ("prob", "base", "book"):
            cols = [f"{name}_{outcome}" for outcome in ("home", "draw", "away")]
            d = frame.dropna(subset=cols)
            if d.empty:
                continue
            p = d[cols].to_numpy(float)
            if not np.isfinite(p).all() or (p < 0).any() or not np.allclose(p.sum(axis=1), 1, atol=.0002):
                raise ValueError(f"Invalid probabilities for {season}")
            p = p / p.sum(axis=1, keepdims=True)
            y = d.result.map({"H": 0, "D": 1, "A": 2}).to_numpy()
            hit = p.argmax(axis=1) == y
            confidence = p.max(axis=1)
            bins = np.minimum((10 * confidence).astype(int), 9)
            calibration = []
            for b in np.unique(bins):
                mask = bins == b
                calibration.append(dict(bin=int(b), n=int(mask.sum()), accuracy=float(hit[mask].mean()),
                                        confidence=float(confidence[mask].mean())))
            result.append(dict(kind=kind, season=season, model=name, rows=len(d),
                               accuracy=float(hit.mean()), calibration=calibration,
                               log_loss=float(-np.log(p[np.arange(len(y)), y].clip(1e-15)).mean()),
                               brier=float(np.square(p - np.eye(3)[y]).sum(axis=1).mean())))
    return result


def valuations(rows):
    data = pd.DataFrame(rows)
    data["minutes_band"] = pd.cut(data.minutes, [-1, 449, 899, 1799, np.inf],
                                  labels=["<450", "450-899", "900-1799", "1800+"])
    results = []
    for season, season_data in data.groupby("season"):
        for group in ("season", "pos", "age_band", "price_band", "minutes_band"):
            for value, part in season_data.groupby(group, observed=True):
                for col in ("prior", "A_Ridge", "A_CatBoost", "B_Ridge", "B_CatBoost", "B_corrected", "C"):
                    d = part.dropna(subset=[col, "actual", "prior"])
                    if d.empty:
                        continue
                    diff = d[col] - d.actual
                    row = dict(season=season, group=group, value=str(value), model=col, rows=len(d),
                               mae_m=float(diff.abs().mean()), rmse_m=float(np.sqrt((diff**2).mean())),
                               median_pct=float((diff / d.actual).abs().median() * 100),
                               direction=float((np.sign(d[col] - d.prior) == np.sign(d.actual - d.prior)).mean()))
                    if col in ("B_corrected", "C"):
                        prefix = col[0]
                        row["coverage"] = float(d.actual.between(d[prefix + "_low"], d[prefix + "_high"]).mean())
                    results.append(row)
    return results


def equivalent(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equivalent(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equivalent(x, y) for x, y in zip(a, b))
    if type(a) in (float, int) and type(b) in (float, int):
        return math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-8)
    if isinstance(a, str) and isinstance(b, str) and a.startswith(("{", "[")) and b.startswith(("{", "[")):
        return equivalent(json.loads(a), json.loads(b))
    return a == b


def differences(table, expected, actual):
    def keyed(rows):
        data = {tuple(r[k] for k in snap.KEYS[table]): r for r in rows}
        if len(data) != len(rows):
            raise ValueError(f"Duplicate key in {table}")
        return data

    old, new = keyed(expected), keyed(actual)
    changes = Counter()
    examples = []
    for key in sorted(old.keys() & new.keys()):
        fields = [k for k in sorted(old[key].keys() | new[key].keys())
                  if (k != "run_at" or table == "match_prediction_scores") and (k not in new[key] or k not in old[key]
                                        or not equivalent(old[key][k], new[key][k]))]
        if fields:
            changes.update(fields)
            if len(examples) < 3:
                examples.append(dict(key=key, fields=fields))
    return dict(rows=len(new), added=len(new.keys() - old.keys()), missing=len(old.keys() - new.keys()),
                fields=dict(changes), examples=examples)


def evaluate(outputs, reference, folder):
    results = {}
    if "match_prediction_scores" in outputs:
        results["matches"] = matches(outputs["match_prediction_scores"])
    if "members" in outputs:
        results["valuations"] = valuations(outputs["members"])
    results["baseline"] = {t: differences(t, reference[t], outputs[t]) for t in snap.KEYS if t in outputs}
    snap.write_json(folder / "evaluation.json", results)
    for name, row in results["baseline"].items():
        print(name, row["rows"], "added", row["added"], "missing", row["missing"], "changed", row["fields"])


def load_run(folder):
    meta = snap.read_json(folder / "run.json")
    path = folder / "outputs.json.gz"
    if meta["evaluate_only"] or snap.digest(path) != meta["outputs_sha256"]:
        raise ValueError("Missing or altered prediction bundle")
    return meta, snap.read_json(path)


def compare(first, second):
    left, a = load_run(first)
    right, b = load_run(second)
    if left["snapshot"] != right["snapshot"] or a.keys() != b.keys():
        raise ValueError("Select runs from the same training snapshot and model selection")
    for section in ("matches", "valuations", "fees"):
        if not equivalent(left.get(section), right.get(section)):
            raise ValueError(f"Model settings or metrics differ for {section}")
    if not equivalent(snap.read_json(first / "evaluation.json"), snap.read_json(second / "evaluation.json")):
        raise ValueError("Evaluation metrics differ")
    for table in a:
        if table in snap.KEYS:
            diff = differences(table, a[table], b[table])
            if diff["added"] or diff["missing"] or diff["fields"]:
                raise ValueError(f"{table}: {diff}")
        elif not equivalent(a[table], b[table]):
            raise ValueError(f"Mismatch in {table}")
        print(table, len(a[table]), "matched")


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    from api.db import engine
    from src.pipeline.valuation_evaluation import diagnostics

    parser = argparse.ArgumentParser(description="Evaluate the latest saved valuation run without retraining.")
    parser.add_argument("--output", type=Path, default=snap.ROOT / "Data/Reports/valuation")
    diagnostics(engine, parser.parse_args().output)
