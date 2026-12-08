"""Shared benchmark rules for every model comparison: metrics, bootstrap, choice rule, reports.

The choice rule is fixed here before any results are produced:
  1. The deciding metric is set per task (lower is better) before running it.
  2. The best model is the one with the lowest mean over scored units (folds or fold-segments).
  3. A simpler model (earlier in the task's complexity order) is chosen instead when its mean is
     within MARGIN of the best and the 95% paired-bootstrap interval of (simpler - best) includes
     zero, i.e. the gap is not significant.
  4. For range forecasts, a model whose p10-p90 coverage is outside COVERAGE (75-85%) cannot win
     unless every candidate is outside; then the result is flagged as not calibrated.
The first rolling origin of every task is used only for tuning and is never scored.
"""

import json
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

REPORTS = Path(__file__).resolve().parent / "reports"
# Runtimes vary by machine and load, so they are kept out of the committed reports.
TIMINGS = Path(__file__).resolve().parents[1] / "data" / "processed" / "timings"
MARGIN = 0.02
BOOTSTRAP = 2000
SEED = 0
QUANTILES = (0.1, 0.5, 0.9)
COVERAGE = (0.75, 0.85)  # allowed p10-p90 coverage for a range forecast to win


def pinball(y: np.ndarray, pred: np.ndarray, q: float) -> np.ndarray:
    diff = y - pred
    return np.maximum(q * diff, (q - 1) * diff)


def quantile_scores(y, p10, p50, p90) -> dict[str, np.ndarray]:
    """Per-row scores. `pinball` is the mean pinball loss over the three quantiles."""
    y, p10, p50, p90 = (np.asarray(a, float) for a in (y, p10, p50, p90))
    losses = [pinball(y, p, q) for p, q in zip((p10, p50, p90), QUANTILES, strict=True)]
    return {
        "pinball": np.mean(losses, axis=0),
        "abs_error": np.abs(y - p50),
        "error": p50 - y,
        "covered": ((y >= p10) & (y <= p90)).astype(float),
        "actual": y,
    }


def summarise(scores: pd.DataFrame, metric: str, unit: list[str]) -> dict:
    """Mean and spread of `metric` across units, plus WAPE, bias and coverage when present."""
    per_unit = scores.groupby(unit)[metric].mean()
    out = {"mean": float(per_unit.mean()), "sd_across_units": float(per_unit.std(ddof=1))}
    if "abs_error" in scores:
        out["wape"] = float(scores["abs_error"].sum() / scores["actual"].sum())
        out["bias_pct"] = float(scores["error"].sum() / scores["actual"].sum())
    if "covered" in scores:
        out["coverage_p10_p90"] = float(scores["covered"].mean())
    return out


def paired_bootstrap(a, b, rng: np.random.Generator) -> list[float]:
    """95% interval of mean(a - b) over paired units, resampling units with replacement."""
    diff = np.asarray(a, float) - np.asarray(b, float)
    draws = rng.integers(0, len(diff), (BOOTSTRAP, len(diff)))
    means = diff[draws].mean(axis=1)
    return [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))]


def coverage(scores: pd.DataFrame) -> dict[str, float]:
    """Share of outcomes inside p10-p90 per model (needs a `covered` column)."""
    return {str(k): float(v) for k, v in scores.groupby("model")["covered"].mean().items()}


def choose(
    scores: pd.DataFrame,
    metric: str,
    unit: list[str],
    order: list[str],
    higher_is_better: bool = False,
    coverage: dict[str, float] | None = None,
) -> dict:
    """Apply the choice rule. `scores` has a `model` column, the unit columns and `metric`.

    With `coverage` (range forecasts), models whose p10-p90 coverage is outside COVERAGE are not
    eligible to win. If no model is inside, all stay eligible and `coverage_guard` says so.
    """
    rng = np.random.default_rng(SEED)
    per_unit = scores.groupby(["model", *unit])[metric].mean().unstack("model")
    per_unit = per_unit[[m for m in order if m in per_unit.columns]].dropna()
    if higher_is_better:
        per_unit = -per_unit
    means = per_unit.mean()
    eligible = list(per_unit.columns)
    guard = "not applied"
    if coverage is not None:
        inside = [m for m in eligible if COVERAGE[0] <= coverage.get(m, -1) <= COVERAGE[1]]
        if inside:
            guard = "applied: only models with p10-p90 coverage in range could win"
            eligible = inside
        else:
            guard = "FAILED: no candidate's p10-p90 coverage is in range; ranges are not calibrated"
    best = means[eligible].idxmin()
    comparison = {}
    for model in per_unit.columns:
        interval = paired_bootstrap(per_unit[model], per_unit[best], rng)
        gap = float((means[model] - means[best]) / abs(means[best]))
        comparison[model] = {
            "gap_vs_best_pct": gap,
            "diff_vs_best_ci95": interval,
            "significantly_worse": interval[0] > 0,
            "eligible": model in eligible,
        }
    chosen = best
    for model in eligible:  # simplest first
        if model == best:
            break
        verdict = comparison[model]
        if verdict["gap_vs_best_pct"] <= MARGIN and not verdict["significantly_worse"]:
            chosen = model
            break
    out = {
        "best": best,
        "chosen": chosen,
        "units_scored": len(per_unit),
        "vs_best": comparison,
        "best_ignoring_guard": str(means.idxmin()),
        "coverage_guard": guard,
    }
    if coverage is not None:
        out["coverage_target"] = list(COVERAGE)
    return out


@contextmanager
def timer(store: dict, key: str):
    start = time.perf_counter()
    yield
    store[key] = store.get(key, 0.0) + time.perf_counter() - start


def write(task: str, report: dict, text: str) -> None:
    """Write the report and note to ml/reports/; runtimes ("seconds") go to TIMINGS instead, so
    rerunning with the same data and seed leaves the committed reports unchanged."""
    REPORTS.mkdir(exist_ok=True)
    report = dict(report)
    if "seconds" in report:
        TIMINGS.mkdir(parents=True, exist_ok=True)
        seconds = json.dumps(report.pop("seconds"), indent=2, default=float)
        (TIMINGS / f"{task}.json").write_text(seconds + "\n")
    (REPORTS / f"{task}.json").write_text(json.dumps(report, indent=2, default=float) + "\n")
    (REPORTS / f"{task}.md").write_text(text)


RUNTIMES = "Runtimes per model: `data/processed/timings/{task}.json` (not committed; they vary by machine)."


def note(
    task: str,
    question: str,
    data: str,
    metric: str,
    report: dict,
    reason: str,
    limits: list[str],
) -> str:
    """One-page decision note. Numbers come from `report`; prose fields are written per task."""
    decision = report["decision"]
    rows = []
    for model, result in report["overall"].items():
        verdict = decision["vs_best"][model]
        low, high = verdict["diff_vs_best_ci95"]
        rows.append(
            f"| {model} | {result['mean']:.4g} | {result['sd_across_units']:.3g} | "
            f"{verdict['gap_vs_best_pct'] * 100:+.1f}% | [{low:.3g}, {high:.3g}] |"
        )
    label = "SYNTHETIC" if report.get("synthetic") else "real data"
    return "\n".join(
        [
            f"# Decision note: {task}",
            "",
            (
                f"Data: **{label}**. Generated by `ml/tasks/{task}.py`; numbers from `{task}.json`. "
                f"{RUNTIMES.format(task=task)}"
            ),
            "",
            f"**Question.** {question}",
            "",
            f"**Data.** {data}",
            "",
            f"**Candidates.** {', '.join(report['overall'])} (simplest first).",
            "",
            f"**Deciding metric (fixed before running).** {metric}",
            "",
            "**Result.**",
            "",
            "| Model | Mean | SD across units | Worse than best by | 95% CI of difference |",
            "|---|---|---|---|---|",
            *rows,
            "",
            (
                f"**Choice.** `{decision['chosen']}` (lowest mean: `{decision['best']}`). "
                f"Rule: the simplest model within {MARGIN:.0%} of the best and not significantly "
                "worse (`ml/bench.py`)."
            ),
            "",
            f"**Reason.** {reason}",
            "",
            "**Limits.**",
            "",
            *[f"- {limit}" for limit in limits],
            "",
        ]
    )


def index() -> dict:
    """Summary of every task report for the Model lab screen: ml/reports/index.json."""
    tasks = {}
    for path in sorted(REPORTS.glob("*.json")):
        report = json.loads(path.read_text())
        if "decision" not in report:
            continue
        tasks[report["task"]] = {
            "synthetic": report.get("synthetic", False),
            "deciding_metric": report["deciding_metric"],
            "chosen": report["decision"]["chosen"],
            "best": report["decision"]["best"],
            "means": {m: r["mean"] for m, r in report["overall"].items()},
            "report": path.name,
            "note": path.with_suffix(".md").name,
        }
    out = {"rule": __doc__.strip(), "tasks": tasks}
    (REPORTS / "index.json").write_text(json.dumps(out, indent=2) + "\n")
    return out


if __name__ == "__main__":
    index()
