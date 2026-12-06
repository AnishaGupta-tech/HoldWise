"""Read-only views over the benchmark and back-test reports in ml/reports.

Nothing is computed here: the numbers, the choice and the written limits all come
from the files the model track writes, so the screens cannot drift from them.
"""

import json
import re
from pathlib import Path

from pydantic import BaseModel

REPORTS = Path(__file__).resolve().parents[2] / "ml" / "reports"

TITLES = {
    "demand_hotel": "Hotel demand forecast",
    "demand_synthetic": "Demand forecast (simulated market)",
    "cancel_hotel": "Hotel cancellation",
    "unconstrain_hotel": "Sold-out correction, hotels",
    "unconstrain_retail": "Sold-out correction, retail sales",
    "unconstrain_synthetic": "Sold-out correction (simulated market)",
    "elasticity_synthetic": "Price elasticity (simulated market)",
    "fares_expedia": "Air fares, Expedia sample",
    "fares_us": "Air fares, US domestic",
    "allocation_synthetic": "Allocation policy (simulated market)",
}
COVERAGE_TARGET = (0.75, 0.85)


class ModelScore(BaseModel):
    name: str
    mean: float
    chosen: bool
    best: bool
    gap_vs_best_pct: float | None = None
    significantly_worse: bool | None = None
    wape: float | None = None
    bias_pct: float | None = None
    coverage_p10_p90: float | None = None


class TaskReport(BaseModel):
    task: str
    title: str
    synthetic: bool
    deciding_metric: str
    higher_is_better: bool
    units_scored: int | None = None
    chosen: str
    best: str
    models: list[ModelScore]
    reason: str
    limits: list[str]
    cautions: list[str]


class ModelLab(BaseModel):
    rule: str
    tasks: list[TaskReport]


class PolicyWeek(BaseModel):
    cumulative_profit: float
    units_held: float
    units_released: float
    units_unsold: float
    capital_committed: float


class ReplayEvent(BaseModel):
    destination: str
    kind: str
    announced_at: str


class ReplayWeek(BaseModel):
    week_start: str
    events: list[ReplayEvent]
    policies: dict[str, PolicyWeek]


class Replay(BaseModel):
    synthetic: bool
    seed: int
    planning_date: str
    note: str
    policies: list[str]
    weeks: list[ReplayWeek]


def _load(name: str) -> dict:
    try:
        return json.loads((REPORTS / name).read_text())
    except FileNotFoundError:
        raise LookupError(name) from None


def _section(text: str, label: str) -> str:
    match = re.search(rf"\*\*{label}\.\*\*\s*(.*?)(?=\n\*\*[A-Z][^*]*\.\*\*|\Z)", text, re.DOTALL)
    return match.group(1).strip() if match else ""


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("`", "")).strip()


def _task(task: str, entry: dict) -> TaskReport:
    report = _load(entry["report"])
    decision = report.get("decision", {})
    overall = report.get("overall", {})
    means = entry["means"]
    best = entry["best"]
    higher = means[best] == max(means.values()) and means[best] != min(means.values())
    versus = decision.get("vs_best", {})
    models = [
        ModelScore(
            name=name,
            mean=mean,
            chosen=name == entry["chosen"],
            best=name == best,
            gap_vs_best_pct=versus.get(name, {}).get("gap_vs_best_pct"),
            significantly_worse=versus.get(name, {}).get("significantly_worse"),
            wape=overall.get(name, {}).get("wape"),
            bias_pct=overall.get(name, {}).get("bias_pct"),
            coverage_p10_p90=overall.get(name, {}).get("coverage_p10_p90"),
        )
        for name, mean in means.items()
    ]
    try:
        note = (REPORTS / entry["note"]).read_text()
    except FileNotFoundError:
        note = ""
    limits = [
        _clean(line[2:]) for line in _section(note, "Limits").splitlines() if line.startswith("- ")
    ]
    cautions = []
    picked = next(m for m in models if m.chosen)
    low, high = COVERAGE_TARGET
    if picked.coverage_p10_p90 is not None and not low <= picked.coverage_p10_p90 <= high:
        cautions.append(
            f"The 10th to 90th percentile band held the actual value {picked.coverage_p10_p90:.0%} of the time. "
            "A calibrated band holds it about 80% of the time, so the stated range is too narrow."
        )
    if entry["synthetic"]:
        cautions.append(
            "Scored on a simulated market. It shows the method works there, not that it works on TBO data."
        )
    return TaskReport(
        task=task,
        title=TITLES.get(task, task.replace("_", " ").capitalize()),
        synthetic=entry["synthetic"],
        deciding_metric=entry["deciding_metric"],
        higher_is_better=higher,
        units_scored=decision.get("units_scored"),
        chosen=entry["chosen"],
        best=best,
        models=models,
        reason=_clean(_section(note, "Reason")),
        limits=limits,
        cautions=cautions,
    )


def model_lab() -> ModelLab:
    index = _load("index.json")
    return ModelLab(
        rule=index["rule"], tasks=[_task(name, entry) for name, entry in index["tasks"].items()]
    )


def replay() -> Replay:
    raw = _load("replay.json")
    weeks = [
        ReplayWeek(
            week_start=week["week_start"],
            events=[ReplayEvent(**event) for event in week["events"]],
            policies={
                name: PolicyWeek(**{k: v for k, v in p.items() if k in PolicyWeek.model_fields})
                for name, p in week["policies"].items()
            },
        )
        for week in raw["weeks"]
    ]
    return Replay(
        synthetic=raw["synthetic"],
        seed=raw["seed"],
        planning_date=raw["planning_date"],
        note=raw["note"],
        policies=list(weeks[0].policies),
        weeks=weeks,
    )
