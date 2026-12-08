"""Read-only views over the benchmark and back-test reports in ml/reports.

Nothing is computed here: the numbers, the choice and the written limits all come
from the files the model track writes, so the screens cannot drift from them.
"""

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from app.models import TaskSource

REPORTS = Path(__file__).resolve().parents[2] / "ml" / "reports"

TITLES = {
    "demand_hotel": "Hotel demand forecast",
    "demand_air": "Air passenger demand, India domestic",
    "demand_holdout_city_to_resort": "Hotel demand, unseen hotel type",
    "demand_unseen42": "Hotel demand, unseen products",
    "demand_upload_resort_hotel": "Hotel demand, uploaded resort hotel",
    "unconstrain_retail_real_stockouts": "Sold-out correction, real retail stock-outs",
    "allocation_stress": "Allocation policy, stressed worlds (simulated)",
    "allocation_real_hotels": "Allocation policy, real hotel bookings",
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
    eligible: bool | None = None
    diff_vs_best_ci95: tuple[float, float] | None = None


class Champion(BaseModel):
    model: str
    mean: float
    since_fingerprint: str | None = None


class TaskReport(BaseModel):
    task: str
    key: str | None = Field(None, description="Leaderboard key <task>@<dataset>")
    title: str
    synthetic: bool
    source: TaskSource
    dataset: str | None = None
    rule_choice: str | None = Field(None, description="Model the choice rule picked this run")
    champion: Champion | None = Field(None, description="Model in use; replaced only when beaten")
    previous_champion: Champion | None = None
    promotion: str | None = None
    coverage_target: tuple[float, float] | None = None
    coverage_guard: str | None = None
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


def _note(name: str | None) -> tuple[str, list[str]]:
    try:
        text = (REPORTS / name).read_text() if name else ""
    except FileNotFoundError:
        text = ""
    limits = [
        _clean(line[2:]) for line in _section(text, "Limits").splitlines() if line.startswith("- ")
    ]
    return _clean(_section(text, "Reason")), limits


def _cautions(picked: ModelScore | None, synthetic: bool) -> list[str]:
    cautions = []
    low, high = COVERAGE_TARGET
    if picked and picked.coverage_p10_p90 is not None and not low <= picked.coverage_p10_p90 <= high:
        cautions.append(
            f"The 10th to 90th percentile band held the actual value {picked.coverage_p10_p90:.0%} of the time. "
            "A calibrated band holds it about 80% of the time, so the stated range is too narrow."
        )
    if synthetic:
        cautions.append(
            "Scored on a simulated market. It shows the method works there, not that it works on TBO data."
        )
    return cautions


def _index_name(task: str, dataset: str, index: dict) -> str:
    """Leaderboard key parts to the report name used in index.json (demand_air@dgca_domestic is
    demand_air)."""
    name = f"{task}_{dataset}"
    return name if name in index or task not in index else task


def _from_board(key: str, entry: dict, index: dict) -> TaskReport:
    name = _index_name(entry["task"], entry["dataset"], index)
    listed = index.get(name, {})
    overall = {}
    if listed:
        try:
            overall = _load(listed["report"]).get("overall", {})
        except LookupError:
            overall = {}
    champion = entry.get("champion") or {}
    in_use = champion.get("model", entry["rule_choice"])
    models = [
        ModelScore(
            name=m["name"],
            mean=m["mean"],
            chosen=m["name"] == in_use,
            best=m["name"] == entry["best"],
            gap_vs_best_pct=m.get("gap_vs_best_pct"),
            significantly_worse=m.get("significantly_worse"),
            wape=overall.get(m["name"], {}).get("wape"),
            bias_pct=overall.get(m["name"], {}).get("bias_pct"),
            coverage_p10_p90=m.get("coverage_p10_p90"),
            eligible=m.get("eligible"),
            diff_vs_best_ci95=m.get("diff_vs_best_ci95"),
        )
        for m in entry["models"]
    ]
    reason, limits = _note(listed.get("note") or f"{name}.md")
    if not reason:
        reason = (
            "The selection step re-run on data not used in development; "
            "see ml/reports/unseen.md. " + entry.get("promotion", "")
        ).strip()
    picked = next((m for m in models if m.chosen), None)
    return TaskReport(
        task=name,
        key=key,
        title=TITLES.get(name, name.replace("_", " ").capitalize()),
        synthetic=entry["synthetic"],
        source=TaskSource.synthetic if entry["synthetic"] else TaskSource.real_data,
        dataset=entry["dataset"],
        rule_choice=entry["rule_choice"],
        champion=champion or None,
        previous_champion=entry.get("previous_champion"),
        promotion=entry.get("promotion"),
        coverage_target=entry.get("coverage_target"),
        coverage_guard=entry.get("coverage_guard"),
        deciding_metric=entry["deciding_metric"],
        higher_is_better=entry["higher_is_better"],
        units_scored=entry.get("units_scored"),
        chosen=in_use,
        best=entry["best"],
        models=models,
        reason=reason,
        limits=limits,
        cautions=_cautions(picked, entry["synthetic"]),
    )


def _from_index(task: str, entry: dict) -> TaskReport:
    """Tasks scored outside the model-selection step (the allocation back-tests)."""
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
    reason, limits = _note(entry.get("note"))
    picked = next((m for m in models if m.chosen), None)
    return TaskReport(
        task=task,
        title=TITLES.get(task, task.replace("_", " ").capitalize()),
        synthetic=entry["synthetic"],
        source=TaskSource.synthetic if entry["synthetic"] else TaskSource.real_data,
        rule_choice=entry["chosen"],
        deciding_metric=entry["deciding_metric"],
        higher_is_better=higher,
        units_scored=decision.get("units_scored"),
        chosen=entry["chosen"],
        best=best,
        models=models,
        reason=reason,
        limits=limits,
        cautions=_cautions(picked, entry["synthetic"]),
    )


def model_lab() -> ModelLab:
    """Every task in the leaderboard (champion and challenger), then the index.json tasks the
    selection step does not cover (allocation back-tests)."""
    index = _load("index.json")
    try:
        board = _load("leaderboard.json")
    except LookupError:
        board = {"entries": {}, "rule": index["rule"]}
    tasks = [_from_board(key, entry, index["tasks"]) for key, entry in board["entries"].items()]
    covered = {t.task for t in tasks}
    tasks += [_from_index(n, e) for n, e in index["tasks"].items() if n not in covered]
    return ModelLab(rule=board.get("rule") or index["rule"], tasks=tasks)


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
