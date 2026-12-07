"""Automatic model selection with champion and challenger, run as a step of every task.

Each task (demand, cancellation, sold-out correction, fares, price response) scores all its
candidates on rolling-origin folds (first fold tuning only) and then calls `select`, which:
  1. applies the choice rule in ml/bench.py (lowest mean of the deciding metric; a simpler model
     wins when within 2% and not significantly worse; for range forecasts the 75-85% coverage
     guard),
  2. compares the winner with the stored champion for the same task and dataset on the same
     folds: the challenger is promoted only if it is significantly better (95% paired bootstrap
     interval of the difference entirely on the better side); otherwise the champion stays,
  3. saves the champion record (score, data fingerprint, library versions, seed) to
     data/processed/champions/<task>__<dataset>.json and the leaderboard to
     ml/reports/leaderboard.json.

Leaderboard format (ml/reports/leaderboard.json, `format_version` 1):
  {"format_version": 1, "rule": str, "entries": {<key>: {
      "task", "dataset", "synthetic", "data_fingerprint", "deciding_metric",
      "higher_is_better", "unit_of_comparison", "units_scored", "coverage_target" (or null),
      "coverage_guard", "seed", "libraries": {name: version},
      "models": [{"name", "mean", "sd_across_units", "gap_vs_best_pct", "diff_vs_best_ci95",
                  "significantly_worse", "eligible", "coverage_p10_p90" (or null)}],
      "rule_choice", "best", "champion": {"model", "mean", "since_fingerprint"},
      "previous_champion" (or null), "promotion": str}}}
`key` is "<task>@<dataset>". Entries are sorted and hold no timestamps, so the same data and
seed give the same file.
"""

import hashlib
import json
import platform
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd

from ml import bench

ROOT = Path(__file__).resolve().parents[1]
CHAMPIONS = ROOT / "data" / "processed" / "champions"
LEADERBOARD = bench.REPORTS / "leaderboard.json"
LIBRARIES = ("numpy", "pandas", "scikit-learn", "lightgbm", "catboost", "statsforecast", "scipy")


def fingerprint(*frames: pd.DataFrame) -> str:
    """Content hash of the input data (row values and column names), 16 hex characters."""
    digest = hashlib.sha256()
    for frame in frames:
        digest.update(",".join(map(str, frame.columns)).encode())
        digest.update(pd.util.hash_pandas_object(frame, index=False).to_numpy().tobytes())
    return digest.hexdigest()[:16]


def libraries() -> dict[str, str]:
    out = {"python": platform.python_version()}
    for name in LIBRARIES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "not installed"
    return out


def _per_unit(scores, metric, unit, higher_is_better) -> pd.DataFrame:
    table = scores.groupby(["model", *unit])[metric].mean().unstack("model").dropna()
    return -table if higher_is_better else table


def promote(per_unit: pd.DataFrame, champion: str, challenger: str) -> tuple[bool, str]:
    """Promote only if the challenger is significantly better on the same units (lower is
    better in `per_unit`)."""
    if champion not in per_unit.columns:
        return True, f"previous champion `{champion}` was not scored on these folds"
    if champion == challenger:
        return False, "rule choice is the current champion"
    rng = np.random.default_rng(bench.SEED)
    low, high = bench.paired_bootstrap(per_unit[challenger], per_unit[champion], rng)
    verdict = f"95% interval of the difference [{low:.4g}, {high:.4g}]"
    if high < 0:
        return True, f"`{challenger}` beat champion `{champion}` significantly ({verdict})"
    return False, (
        f"`{challenger}` did not beat champion `{champion}` significantly ({verdict}); "
        "champion kept"
    )


def select(
    task: str,
    dataset: str,
    scores: pd.DataFrame,
    metric: str,
    unit: list[str],
    order: list[str],
    data_fingerprint: str,
    synthetic: bool,
    deciding_metric: str,
    higher_is_better: bool = False,
    coverage: dict[str, float] | None = None,
    seed: int = bench.SEED,
) -> dict:
    """Choose the winner, settle champion versus challenger, save and return the decision."""
    decision = bench.choose(scores, metric, unit, order, higher_is_better, coverage)
    per_unit = _per_unit(scores, metric, unit, higher_is_better)
    key = f"{task}@{dataset}"
    path = CHAMPIONS / f"{task}__{dataset}.json"
    previous = json.loads(path.read_text()) if path.exists() else None
    challenger = decision["chosen"]
    if previous is None:
        promoted, why = True, "no previous champion: rule choice becomes champion"
    else:
        promoted, why = promote(per_unit, previous["model"], challenger)
    champion = challenger if promoted else previous["model"]
    sign = -1 if higher_is_better else 1
    means, sds = per_unit.mean() * sign, per_unit.std(ddof=1)
    models = [
        {
            "name": m,
            "mean": float(means[m]),
            "sd_across_units": float(sds[m]),
            "gap_vs_best_pct": decision["vs_best"][m]["gap_vs_best_pct"],
            "diff_vs_best_ci95": decision["vs_best"][m]["diff_vs_best_ci95"],
            "significantly_worse": decision["vs_best"][m]["significantly_worse"],
            "eligible": decision["vs_best"][m].get("eligible", True),
            "coverage_p10_p90": None if coverage is None else coverage.get(m),
        }
        for m in order
        if m in per_unit.columns
    ]
    record = {
        "task": task,
        "dataset": dataset,
        "model": champion,
        "mean": float(means[champion]) if champion in means else None,
        "since_fingerprint": data_fingerprint if promoted else previous["since_fingerprint"],
        "data_fingerprint": data_fingerprint,
        "seed": seed,
        "libraries": libraries(),
    }
    CHAMPIONS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    entry = {
        "task": task,
        "dataset": dataset,
        "synthetic": synthetic,
        "data_fingerprint": data_fingerprint,
        "deciding_metric": deciding_metric,
        "higher_is_better": higher_is_better,
        "unit_of_comparison": unit,
        "units_scored": decision["units_scored"],
        "coverage_target": decision.get("coverage_target"),
        "coverage_guard": decision["coverage_guard"],
        "seed": seed,
        "libraries": record["libraries"],
        "models": models,
        "rule_choice": challenger,
        "best": decision["best"],
        "champion": {k: record[k] for k in ("model", "mean", "since_fingerprint")},
        "previous_champion": None
        if previous is None
        else {k: previous[k] for k in ("model", "mean", "since_fingerprint")},
        "promotion": why,
    }
    board = json.loads(LEADERBOARD.read_text()) if LEADERBOARD.exists() else {"entries": {}}
    board["format_version"] = 1
    board["rule"] = bench.__doc__.strip()
    board["entries"][key] = entry
    board["entries"] = dict(sorted(board["entries"].items()))
    LEADERBOARD.write_text(json.dumps(board, indent=2, default=float) + "\n")
    return {**decision, "champion": champion, "promotion": why, "leaderboard_key": key}
