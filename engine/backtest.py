"""Backtest of buying policies, efficient frontier, terms sensitivity and season replay.

Run: uv run python -m engine.backtest
SYNTHETIC world only. Writes ml/reports/allocation_synthetic.json and .md (decision note),
ml/reports/replay.json (weekly states for the Season replay screen) and
data/processed/engine/plan_seed0.parquet (the chosen plan, read by engine/service.py).

Each policy plans at a date with only the information known then (engine/plan.py). It is then
scored on demand drawn from the true synthetic process for the planned weeks, which includes
disruptions the planner could not see, and on the one demand path that actually occurred.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from engine import plan
from ml import bench, synth

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed" / "engine"
ORIGINS = [pd.Timestamp("2025-10-06"), pd.Timestamp("2026-05-04")]
SEEDS = (0, 1, 2)
TRUE_DRAWS = 300
BUDGET_SHARE = 0.3  # budget = this share of the capital needed to buy every lot's mean forecast
RISK_SHARE = 0.05  # CVaR95 loss limit = this share of the budget
ORDER = ["last_year_growth", "mean_forecast", "greedy", "newsvendor", "milp_cvar"]


def true_demand(seed: int, lots: plan.Lots, draws: int):
    """Net demand at base price from the generating process (draws x lots x 7), the path that
    actually occurred (1 x lots x 7), and the true elasticities."""
    truth = synth.load(seed, "truth").set_index(["product_key", "travel_date"])
    bookings = synth.load(seed, "bookings")
    cancelled = bookings.groupby("product_key")["status"].apply(lambda s: (s == "cancelled").mean())
    world = synth.params(seed)
    rng = np.random.default_rng(1000 + synth.rng_seed(seed))
    shape = world["demand_gamma_shape"]
    groups = lots.table["destination"] + "|" + lots.table["week"].astype(str)
    codes, uniques = pd.factorize(groups)
    means, actual, keep = [], [], []
    for lot in lots.table.itertuples():
        index = [(lot.product_key, n) for n in pd.date_range(lot.week, periods=7)]
        means.append(truth.loc[index, "true_mean"].to_numpy())
        actual.append(truth.loc[index, "true_demand"].to_numpy())
        keep.append(1 - cancelled[lot.product_key])
    means, actual = np.array(means), np.array(actual)
    keep = np.broadcast_to(np.array(keep)[:, None], means.shape)
    shock_sd = world["destination_week_shock_sd"]
    shock = np.exp(rng.normal(0, shock_sd, (draws, len(uniques))))[:, codes][:, :, None]
    global_sd = world.get("global_week_shock_sd", 0.0)
    if global_sd > 0:  # shock shared by every destination in the same week (stress worlds)
        week_codes, week_list = pd.factorize(lots.table["week"])
        shared = np.exp(rng.normal(0, global_sd, (draws, len(week_list))))
        shock = shock * shared[:, week_codes][:, :, None]
    gross = rng.poisson(means * rng.gamma(shape, 1 / shape, (draws, *means.shape)) * shock)
    net = rng.binomial(gross, keep)
    net_actual = rng.binomial(actual, keep)[None]
    elasticity = synth.load(seed, "products").set_index("product_key")["elasticity"].to_dict()
    return net.astype(float), net_actual.astype(float), elasticity


def _choice(cands, chosen, i):
    if i in chosen:
        row = cands.loc[chosen[i]]
        return row["option"], int(row["qty"]), float(row["multiplier"]), float(row["unit_cost"])
    return "free_sale", 0, 1.0, 0.0


def evaluate(picks, cands, lots, demand_draws, elasticity, seed, origin) -> dict:
    """Portfolio outcome of a plan on given demand draws; lots not picked stay on free sale."""
    release = plan.release_shares(seed, origin)
    world = synth.params(seed)
    totals = {
        k: np.zeros(demand_draws.shape[0]) for k in ("profit", "held", "unsold", "missed", "demand")
    }
    chosen = {int(cands.loc[i, "lot"]): i for i in picks}
    for i, lot in enumerate(lots.table.itertuples()):
        option, qty, m, cost = _choice(cands, chosen, i)
        out = plan.lot_profit(
            demand_draws[:, i, :],
            lots.price[i],
            lot.capacity,
            elasticity[lot.product_key],
            option,
            qty,
            m,
            cost,
            release.get(option),
            np.random.default_rng(i),
            world["terms"].get(option),
            world["free_sale_cost_share_of_price"],
        )
        for key in totals:
            totals[key] += out[key]
    return totals


def summary(totals: dict, capital: float) -> dict:
    profit = totals["profit"]
    return {
        "expected_incremental_profit": float(profit.mean()),
        "cvar95_loss": plan.cvar_loss(profit),
        "probability_of_loss": float((profit < 0).mean()),
        "unsold_share_of_units_held": float(totals["unsold"].sum() / max(totals["held"].sum(), 1)),
        "missed_share_of_demand": float(totals["missed"].sum() / totals["demand"].sum()),
        "capital": capital,
    }


def plan_inputs(seed, origin, cost_factor: float = 1.0) -> dict:
    """Lots, scenarios and candidates at one planning date, plus the default budget and limit."""
    lots = plan.build_lots(seed, origin)
    risk = plan.disruption_risk(seed, origin)
    scen = plan.scenarios(lots, risk=risk, seed=seed)
    cands, profits = plan.candidates(seed, origin, lots, scen, cost_factor)
    need = cands[(cands["level"] == 1.0) & (cands["multiplier"] == 1.0)]
    budget = BUDGET_SHARE * need.groupby("lot")["capital"].min().sum()
    return {
        "lots": lots,
        "risk": risk,
        "scen": scen,
        "cands": cands,
        "profits": profits,
        "budget": budget,
        "limit": RISK_SHARE * budget,
    }


def plan_all(seed, origin, cost_factor: float = 1.0, time_limit: float = 120):
    inputs = plan_inputs(seed, origin, cost_factor)
    lots, risk, scen = inputs["lots"], inputs["risk"], inputs["scen"]
    cands, profits = inputs["cands"], inputs["profits"]
    budget, limit = inputs["budget"], inputs["limit"]
    seconds, picks = {}, {}
    policies = {
        "last_year_growth": lambda: plan.policy_last_year(cands, lots, budget, seed),
        "mean_forecast": lambda: plan.policy_mean_forecast(cands, lots, budget),
        "greedy": lambda: plan.policy_greedy(cands, budget),
        "newsvendor": lambda: plan.policy_newsvendor(cands, budget),
        "milp_cvar": lambda: _milp(cands, profits, budget, limit, time_limit),
    }
    solver = None
    for name, policy in policies.items():
        with bench.timer(seconds, name):
            picks[name] = policy()
        if name == "milp_cvar":
            picks[name], solver = picks[name]
    return {
        "lots": lots,
        "risk": risk,
        "scen": scen,
        "cands": cands,
        "profits": profits,
        "budget": budget,
        "limit": limit,
        "picks": picks,
        "seconds": seconds,
        "solver": solver,
    }


def _capital(cands, chosen) -> float:
    return float(cands.loc[chosen, "capital"].sum()) if chosen else 0.0


def _milp(cands, profits, budget, limit, time_limit=120):
    return plan.optimise(cands, profits, budget, limit, time_limit=time_limit, return_info=True)


def _unit(world, origin, time_limit) -> dict:
    """Plan at one (world, origin) and score every policy; runs in a worker process."""
    p = plan_all(world, origin, time_limit=time_limit)
    draws, actual, elasticity = true_demand(world, p["lots"], TRUE_DRAWS)
    inside = (actual[0] >= p["lots"].p10) & (actual[0] <= p["lots"].p90)
    rows = []
    for name, chosen in p["picks"].items():
        planned = p["profits"][chosen].sum(axis=0) if chosen else np.zeros(plan.SCENARIOS)
        true = summary(
            evaluate(chosen, p["cands"], p["lots"], draws, elasticity, world, origin),
            _capital(p["cands"], chosen),
        )
        real = evaluate(chosen, p["cands"], p["lots"], actual, elasticity, world, origin)
        rows.append(
            {
                "model": name,
                "seed": str(world),
                "origin": str(origin.date()),
                "budget": p["budget"],
                "risk_limit_cvar95": p["limit"],
                "lots_bought": len(chosen),
                "full_commitment": float(
                    (p["cands"].loc[chosen, "unit_cost"] * p["cands"].loc[chosen, "qty"] * 7).sum()
                )
                if chosen
                else 0.0,
                "planned_expected_profit": float(planned.mean()),
                "planned_cvar95_loss": plan.cvar_loss(planned),
                "risk_limit_binding_in_plan": bool(plan.cvar_loss(planned) >= 0.99 * p["limit"]),
                **{f"true_{k}": v for k, v in true.items()},
                "actual_path_profit": float(real["profit"][0]),
                "breaches_risk_limit": bool(true["cvar95_loss"] > p["limit"]),
                **({"solver": p["solver"]} if name == "milp_cvar" else {}),
            }
        )
    return {
        "rows": rows,
        "seconds": p["seconds"],
        "coverage": {
            "world": str(world),
            "origin": str(origin.date()),
            "share_lot_nights_inside_p10_p90": float(inside.mean()),
        },
    }


def _limit_threads():
    import os

    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "2"


def run(
    worlds, origins, task: str, keep_replay: bool = False, workers: int = 1, time_limit: float = 120
) -> dict:
    """Plan at every (world, origin), score every policy on the true process, summarise.
    With `workers` > 1 the plans run in separate processes (results are identical: every
    random draw is seeded per world and lot)."""
    jobs = [(w, o) for w in worlds for o in origins]
    if workers > 1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(workers, mp_context=context, initializer=_limit_threads) as pool:
            futures = [pool.submit(_unit, w, o, time_limit) for w, o in jobs]
            results = []
            for (w, o), f in zip(jobs, futures, strict=True):
                results.append(f.result())
                print(f"{task}: {w} origin {o.date()} done", flush=True)
    else:
        results = []
        for w, o in jobs:
            results.append(_unit(w, o, time_limit))
            print(f"{task}: {w} origin {o.date()} done", flush=True)
    rows = [r for result in results for r in result["rows"]]
    coverage = [result["coverage"] for result in results]
    seconds_all = {}
    for result in results:
        for k, v in result["seconds"].items():
            seconds_all[k] = seconds_all.get(k, 0) + v
    replay_inputs = None
    scores = pd.DataFrame(rows)
    scores["series"] = scores["origin"]
    overall = {}
    for name in ORDER:
        part = scores[scores["model"] == name]
        overall[name] = {
            "mean": float(part["true_expected_incremental_profit"].mean()),
            "sd_across_units": float(part["true_expected_incremental_profit"].std(ddof=1)),
            "cvar95_loss": float(part["true_cvar95_loss"].mean()),
            "probability_of_loss": float(part["true_probability_of_loss"].mean()),
            "unsold_share": float(part["true_unsold_share_of_units_held"].mean()),
            "missed_share": float(part["true_missed_share_of_demand"].mean()),
            "capital": float(part["true_capital"].mean()),
            "full_commitment": float(part["full_commitment"].mean()),
            "return_on_upfront_capital": float(
                part["true_expected_incremental_profit"].sum() / max(part["true_capital"].sum(), 1)
            ),
            "return_on_full_commitment": float(
                part["true_expected_incremental_profit"].sum()
                / max(part["full_commitment"].sum(), 1)
            ),
            "actual_path_profit": float(part["actual_path_profit"].mean()),
            "risk_limit_breaches": int(part["breaches_risk_limit"].sum()),
            "risk_limit_binding_in_plan": int(part["risk_limit_binding_in_plan"].sum()),
            "units": len(part),
        }
    report = {
        "task": task,
        "synthetic": True,
        "deciding_metric": "expected incremental profit over free sale (INR) under the true "
        "demand process, per world and planning date; CVaR95 loss reported against the limit",
        "unit_of_comparison": ["seed", "origin"],
        "settings": {
            "worlds": [str(w) for w in worlds],
            "origins": [str(o.date()) for o in origins],
            "budget_share": BUDGET_SHARE,
            "risk_share_of_budget": RISK_SHARE,
            "true_draws": TRUE_DRAWS,
            "planning_scenarios": plan.SCENARIOS,
            "weeks": plan.WEEKS,
            "lead_min_days": plan.LEAD_MIN,
            "planner_assumed": plan.ASSUMED,
            "world_assumed": synth.params(worlds[0]),
        },
        "overall": overall,
        "planning_forecast_coverage": coverage,
        "by_unit": rows,
        "seconds": seconds_all,
        "decision": bench.choose(
            scores,
            "true_expected_incremental_profit",
            ["seed", "series"],
            ORDER,
            higher_is_better=True,
        ),
    }
    return report, replay_inputs


def frontier(world, origin) -> list[dict]:
    """Optimiser results across budgets and CVaR95 limits, scored on the true process."""
    p = plan_all(world, origin)
    draws, _, elasticity = true_demand(world, p["lots"], TRUE_DRAWS)
    points = []
    for budget_share in (0.1, 0.2, 0.3, 0.5):
        budget = p["budget"] / BUDGET_SHARE * budget_share
        for risk_share in (0.01, 0.025, 0.05, 0.1, None):
            limit = None if risk_share is None else risk_share * budget
            chosen, info = _milp(p["cands"], p["profits"], budget, limit, time_limit=60)
            if not chosen and info["cut_short"]:
                points.append(
                    {
                        "world": str(world),
                        "origin": str(origin.date()),
                        "budget": budget,
                        "risk_limit_cvar95": limit,
                        "no_solution_within_time_limit": True,
                        "solver": info,
                    }
                )
                continue
            planned = p["profits"][chosen].sum(axis=0) if chosen else np.zeros(plan.SCENARIOS)
            true = summary(
                evaluate(chosen, p["cands"], p["lots"], draws, elasticity, world, origin),
                _capital(p["cands"], chosen),
            )
            points.append(
                {
                    "world": str(world),
                    "origin": str(origin.date()),
                    "budget": budget,
                    "risk_limit_cvar95": limit,
                    "planned_expected_profit": float(planned.mean()),
                    "planned_cvar95_loss": plan.cvar_loss(planned),
                    "risk_limit_binding_in_plan": bool(
                        limit is not None and plan.cvar_loss(planned) >= 0.99 * limit
                    ),
                    "solver": info,
                    **true,
                }
            )
    return points


def risk_return_frontier(world, origin, steps: int = 10, step_share: float = 0.005) -> list[dict]:
    """Expected profit against the CVaR95 limit at the default budget, tightening the limit from
    the unconstrained plan's CVaR95 until no plan meets it. A negative limit means the average
    of the worst 5% of scenarios must still earn at least that much. Each point is re-scored on
    the true process."""
    p = plan_inputs(world, origin)
    draws, _, elasticity = true_demand(world, p["lots"], TRUE_DRAWS)
    free, info = _milp(p["cands"], p["profits"], p["budget"], None, time_limit=120)
    base = p["profits"][free].sum(axis=0)
    start, scale = plan.cvar_loss(base), abs(base.mean())
    points = []
    for k in range(steps + 1):
        limit = start - k * step_share * scale
        chosen, info = _milp(p["cands"], p["profits"], p["budget"], limit, time_limit=120)
        if not chosen:
            points.append({"risk_limit_cvar95": limit, "feasible": False, "solver": info})
            break
        planned = p["profits"][chosen].sum(axis=0)
        true = summary(
            evaluate(chosen, p["cands"], p["lots"], draws, elasticity, world, origin),
            _capital(p["cands"], chosen),
        )
        points.append(
            {
                "risk_limit_cvar95": limit,
                "feasible": True,
                "planned_expected_profit": float(planned.mean()),
                "planned_cvar95_loss": plan.cvar_loss(planned),
                "binding": bool(abs(plan.cvar_loss(planned) - limit) <= 0.01 * scale),
                "solver": info,
                **true,
            }
        )
    return points


def frontier_markdown(points: list[dict], label: str) -> str:
    """Table of the risk-return frontier for the decision note (INR millions)."""
    lines = [
        f"## Risk-return frontier ({label})",
        "",
        (
            "CVaR95 limit tightened step by step from the unconstrained plan's value (negative: the "
            "worst 5% must still earn that much). Planned on the scenarios, then re-scored on the "
            "true process. INR millions."
        ),
        "",
        (
            "| CVaR95 limit | Planned expected profit | Planned CVaR95 | Binding | True expected "
            "profit | True CVaR95 |"
        ),
        "|---|---|---|---|---|---|",
    ]
    for p in points:
        if not p["feasible"]:
            lines.append(
                f"| {p['risk_limit_cvar95'] / 1e6:.2f} | no plan meets the limit | | | | |"
            )
            continue
        lines.append(
            f"| {p['risk_limit_cvar95'] / 1e6:.2f} | {p['planned_expected_profit'] / 1e6:.2f} | "
            f"{p['planned_cvar95_loss'] / 1e6:.2f} | {'yes' if p['binding'] else 'no'} | "
            f"{p['expected_incremental_profit'] / 1e6:.2f} | {p['cvar95_loss'] / 1e6:.2f} |"
        )
    return "\n".join(lines) + "\n"


# One assumption changed at a time on base world 0, latest planning date.
TERM_VARIANTS = [
    ("baseline", {}, {}, 1.0),
    ("contract unit costs +5%", {}, {}, 1.05),
    ("contract unit costs -5%", {}, {}, 0.95),
    ("free-sale cost share 0.85 (was 0.88)", {"free_sale_cost_share_of_price": 0.85}, {}, 1.0),
    ("free-sale cost share 0.91 (was 0.88)", {"free_sale_cost_share_of_price": 0.91}, {}, 1.0),
    (
        "release dates 14 days earlier",
        {
            "terms": {
                "releasable_allotment": {"release_days_before": 35},
                "air_series": {"release_days_before": 44},
            }
        },
        {},
        1.0,
    ),
    (
        "no refund after release (air series 0.5 -> 0)",
        {"terms": {"air_series": {"refund_after_release": 0.0}}},
        {},
        1.0,
    ),
    (
        "upfront payment doubled (capped at 100%)",
        {
            "terms": {
                "releasable_allotment": {"pay_share_upfront": 0.4},
                "air_series": {"pay_share_upfront": 0.5},
            }
        },
        {},
        1.0,
    ),
    (
        "planner destination-week factor 0.25 (was 0.5)",
        {},
        {"destination_week_factor_weight": 0.25},
        1.0,
    ),
    (
        "planner destination-week factor 0.75 (was 0.5)",
        {},
        {"destination_week_factor_weight": 0.75},
        1.0,
    ),
]


def term_sensitivity(world=0, origin=None) -> list[dict]:
    """Effect of each assumed term on greedy and the optimiser (true-process scores). Changes
    apply to both the plan and the scoring, i.e. as if the world had those terms."""
    origin = origin or ORIGINS[-1]
    out = []
    for label, world_override, planner_override, cost_factor in TERM_VARIANTS:
        saved = dict(plan.ASSUMED)
        synth.OVERRIDES.clear()
        synth.OVERRIDES.update(world_override)
        plan.ASSUMED.update(planner_override)
        try:
            p = plan_all(world, origin, cost_factor)
            draws, _, elasticity = true_demand(world, p["lots"], TRUE_DRAWS)
            row = {"assumption": label}
            for name in ("greedy", "milp_cvar"):
                result = summary(
                    evaluate(
                        p["picks"][name], p["cands"], p["lots"], draws, elasticity, world, origin
                    ),
                    _capital(p["cands"], p["picks"][name]),
                )
                row[name] = result
            out.append(row)
        finally:
            synth.OVERRIDES.clear()
            plan.ASSUMED.clear()
            plan.ASSUMED.update(saved)
        print(f"sensitivity: {label} done", flush=True)
    return out


def sensitivity_markdown(rows: list[dict]) -> str:
    base = rows[0]["milp_cvar"]["expected_incremental_profit"]
    lines = [
        "## Sensitivity of results to each assumed term",
        "",
        (
            "SYNTHETIC. Generated by `engine/backtest.py` (base world 0, planning date "
            f"{ORIGINS[-1].date()}); one assumption changed at a time, applied to the plan and to "
            "the true-process scoring. INR millions."
        ),
        "",
        (
            "| Assumption changed | Optimiser expected profit | Change vs baseline | Optimiser "
            "CVaR95 loss | Optimiser capital | Greedy expected profit |"
        ),
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        m, g = row["milp_cvar"], row["greedy"]
        change = m["expected_incremental_profit"] / base - 1
        lines.append(
            f"| {row['assumption']} | {m['expected_incremental_profit'] / 1e6:.1f} | "
            f"{change:+.1%} | {m['cvar95_loss'] / 1e6:.1f} | {m['capital'] / 1e6:.1f} | "
            f"{g['expected_incremental_profit'] / 1e6:.1f} |"
        )
    lines.append("")
    lines.append(
        "Not varied here (need a regenerated world): capacity over base demand, demand noise, "
        "disruption rates; the stress world (`ml/reports/allocation_stress.md`) changes several "
        "of these together."
    )
    return "\n".join(lines) + "\n"


def plan_table(p) -> pd.DataFrame:
    """One row per lot with the optimiser's choice (free sale when nothing was bought)."""
    lots, cands, profits, scen = p["lots"], p["cands"], p["profits"], p["scen"]
    chosen = {int(cands.loc[i, "lot"]): i for i in p["picks"]["milp_cvar"]}
    rows = []
    for i, lot in enumerate(lots.table.itertuples()):
        week = scen[:, i, :].sum(axis=1)
        # Capacity is used at booking time, before cancellations, so pressure uses gross demand.
        gross = scen[:, i, :] / max(lot.keep, 1e-6)
        row = {
            "lot_id": lot.lot_id,
            "product_key": lot.product_key,
            "product_type": lot.product_type,
            "destination": lot.destination,
            "week": lot.week,
            "capacity": lot.capacity,
            "demand_p10": float(np.quantile(week, 0.1)),
            "demand_p50": float(np.quantile(week, 0.5)),
            "demand_p90": float(np.quantile(week, 0.9)),
            "gross_demand_p50": float(np.quantile(gross.sum(axis=1), 0.5)),
            "sellout_risk": float((gross > lot.capacity).any(axis=1).mean()),
            "price": float(lots.price[i].mean()),
            "elasticity_est": lot.elasticity_est,
            "option": "free_sale",
            "qty_per_night": 0,
            "multiplier": 1.0,
            "unit_cost": 0.0,
            "capital": 0.0,
            "expected_profit": 0.0,
            "cvar95_loss": 0.0,
        }
        if i in chosen:
            c = cands.loc[chosen[i]]
            row.update(
                {
                    "option": c["option"],
                    "qty_per_night": int(c["qty"]),
                    "multiplier": float(c["multiplier"]),
                    "unit_cost": float(c["unit_cost"]),
                    "capital": float(c["capital"]),
                    "expected_profit": float(c["expected_profit"]),
                    "cvar95_loss": max(0.0, plan.cvar_loss(profits[chosen[i]])),
                }
            )
        rows.append(row)
    return pd.DataFrame(rows)


def season_replay(p, actual, elasticity, seed, origin) -> dict:
    """Week-by-week states for each policy on the demand path that actually occurred."""
    lots, cands = p["lots"], p["cands"]
    release = plan.release_shares(seed, origin)
    world = synth.params(seed)
    events = synth.load(seed, "event_multipliers")
    entries = []
    for name, chosen in p["picks"].items():
        for idx in chosen:
            row = cands.loc[idx]
            i = int(row["lot"])
            lot = lots.table.iloc[i]
            out = plan.lot_profit(
                actual[:, i, :],
                lots.price[i],
                lot["capacity"],
                elasticity[lot["product_key"]],
                row["option"],
                int(row["qty"]),
                row["multiplier"],
                row["unit_cost"],
                release.get(row["option"]),
                np.random.default_rng(i),
                world["terms"].get(row["option"]),
                world["free_sale_cost_share_of_price"],
            )
            release_day = plan.release_date(row["option"], lot["week"], world["terms"])
            entries.append(
                {
                    "policy": name,
                    "week": lot["week"],
                    "release_week": release_day if release_day is not None else pd.NaT,
                    "committed": int(row["qty"]) * 7,
                    "held": float(out["held"][0]),
                    "unsold": float(out["unsold"][0]),
                    "profit": float(out["profit"][0]),
                    "capital": float(row["capital"]),
                }
            )
    ledger = pd.DataFrame(entries)
    start = origin - pd.Timedelta(days=origin.day_of_week)
    weeks = pd.date_range(start, lots.table["week"].max() + pd.Timedelta(weeks=1), freq="7D")
    states = []
    for week_start in weeks:
        end = week_start + pd.Timedelta(days=7)
        active = events[
            (events["starts_on"] < end)
            & (events["ends_on"] >= week_start)
            & events["destination"].notna()
            & (events["announced_at"].dt.tz_localize(None) < end)
        ]
        state = {
            "week_start": str(week_start.date()),
            "events": [
                {
                    "destination": e.destination,
                    "kind": e.kind,
                    "announced_at": str(e.announced_at.date()),
                }
                for e in active.itertuples()
            ],
            "policies": {},
        }
        for name in p["picks"]:
            part = ledger[ledger["policy"] == name] if len(ledger) else ledger
            if part.empty:
                state["policies"][name] = {
                    k: 0
                    for k in (
                        "cumulative_profit",
                        "units_held",
                        "units_released",
                        "units_unsold",
                        "capital_committed",
                        "releases_due_next_2_weeks",
                    )
                }
                continue
            released = part["release_week"].notna() & (part["release_week"] < end)
            travelled = part["week"] < end
            held = np.where(travelled, 0, np.where(released, part["held"], part["committed"]))
            due = (
                part["release_week"].notna()
                & (part["release_week"] >= end)
                & (part["release_week"] < end + pd.Timedelta(weeks=2))
            )
            state["policies"][name] = {
                "cumulative_profit": float(part.loc[travelled, "profit"].sum()),
                "units_held": float(held.sum()),
                "units_released": float((part["committed"] - part["held"])[released].sum()),
                "units_unsold": float(part.loc[travelled, "unsold"].sum()),
                "capital_committed": float(part["capital"].sum()),
                "releases_due_next_2_weeks": int(due.sum()),
            }
        states.append(state)
    return {
        "synthetic": True,
        "seed": seed,
        "planning_date": str(origin.date()),
        "note": "SYNTHETIC. Profit is incremental over free sale, recognised in the travel "
        "week. Releases follow the rule in engine/plan.py.",
        "weeks": states,
    }


QUESTION = (
    "Given a maximum budget, which lots should be bought, on which contract, in what quantity and "
    "at what price, so that profit over free sale is highest without an unacceptable bad tail?"
)
METRIC = (
    "Expected incremental profit over free sale (INR) under the true demand process, per world "
    "and planning date (higher is better); CVaR95, unsold and missed demand reported."
)
COMMON_LIMITS = [
    (
        "SYNTHETIC world: contract terms, the free-sale cost share and the assumption that lot "
        "units come on top of free-sale capacity are assumptions. Profit levels depend on them; "
        "see the sensitivity table in ml/reports/synthetic_assumptions.md."
    ),
    (
        "One plan per planning date. The weekly re-plan (top up, reprice) is not simulated; the "
        "release rule is the only in-season action."
    ),
    (
        "Planning scenarios include disruption risk estimated from past events; the true process "
        "also contains events the planner could not see."
    ),
    "Nothing here is TBO data; the market, contract terms and prices are simulated.",
]
BASE_LIMITS = [
    *COMMON_LIMITS,
    "Six units (3 worlds x 2 planning dates) give wide intervals.",
    (
        "In this base world no policy lost money in the worst 5% of true-process draws, so the "
        "default CVaR limit (5% of budget) did not bind and the headline result is not evidence "
        "of risk control. The risk-return frontier below tightens the limit from the "
        "unconstrained plan's CVaR95: it binds there, and a limit 0.5% of expected profit "
        "tighter is already infeasible. The plan that maximises expected profit is also, within "
        "that margin, the plan with the best worst 5%, so no risk-return trade-off exists in "
        "this world and the limit cannot be shown changing the decision."
    ),
    (
        "Return on capital near 100% is an artefact, not a finding: `capital` counts only the "
        "upfront payment (20% for allotments, 25% for air series, 100% for blocks), and lot "
        "units are assumed to come on top of free-sale capacity, so they capture demand free "
        "sale would miss at assumed contract discounts. Return on the full contract value is "
        "reported next to it (`return_on_full_commitment`)."
    ),
]
STRESS_LIMITS = [
    *COMMON_LIMITS,
    (
        "The CVaR limit is breached by the plans of the simple policies (last year plus growth, "
        "mean forecast) but never binds for the optimiser at the default limit. Tightening it "
        "from the optimiser's own CVaR95 (frontier below) binds at that value and is infeasible "
        "2% tighter: here too the profit-maximising plan already has the best achievable worst "
        "5%, so no risk-return trade-off was found."
    ),
    (
        "The stress world is deliberately harsh (frequent severe disruptions, a demand shortfall "
        "the history does not show, shocks shared across destinations, stricter terms). It tests "
        "behaviour under bad conditions; its numbers are not a forecast."
    ),
]
STRESS_WORLDS = [synth.world_name(i, "stress") for i in range(10)]
STRESS_ORIGINS = [
    pd.Timestamp(d)
    for d in ("2025-10-06", "2025-12-01", "2026-02-02", "2026-04-06", "2026-06-01", "2026-08-03")
]


def _reason(report: dict) -> str:
    d, o = report["decision"], report["overall"]
    c = o[d["chosen"]]
    units = c["units"]
    return (
        f"`{d['chosen']}` is chosen by the rule (highest expected incremental profit: "
        f"`{d['best']}`). Under the true process it earns {c['mean'] / 1e6:.1f}m INR per plan on "
        f"{c['capital'] / 1e6:.1f}m capital; CVaR95 loss {c['cvar95_loss'] / 1e6:.1f}m (negative "
        f"means even the worst 5% made money); risk limit binding in the plan in "
        f"{c['risk_limit_binding_in_plan']} of {units} units and breached on the true process in "
        f"{c['risk_limit_breaches']} of {units}. "
        + (
            f"Return on upfront capital {c['return_on_upfront_capital']:.0%}; on the full "
            f"contract value {c['return_on_full_commitment']:.0%}. "
            if "return_on_full_commitment" in c
            else ""
        )
        + "Expected profit of the others (m INR): "
        + ", ".join(f"{m} {o[m]['mean'] / 1e6:.1f}" for m in ORDER if m != d["chosen"])
        + "."
    )


def main(profile: str = "base") -> None:
    if profile == "base":
        report, _ = run(SEEDS, ORIGINS, "allocation_synthetic", keep_replay=False)
        report["frontier"] = frontier(0, ORIGINS[-1])
        report["risk_return_frontier"] = risk_return_frontier(0, ORIGINS[-1])
        report["frontier_label"] = f"base world 0, planning date {ORIGINS[-1].date()}"
        report["term_sensitivity"] = term_sensitivity()
        p = plan_all(0, ORIGINS[-1])
        _, actual, elasticity = true_demand(0, p["lots"], 1)
        report["disruption_risk_seed0"] = p["risk"]
        OUT.mkdir(parents=True, exist_ok=True)
        plan_table(p).to_parquet(OUT / "plan_seed0.parquet", index=False)
        replay = season_replay(p, actual, elasticity, 0, ORIGINS[-1])
        (bench.REPORTS / "replay.json").write_text(json.dumps(replay, indent=2, default=str) + "\n")
        md = bench.REPORTS / "synthetic_assumptions.md"
        text = md.read_text().split("## Sensitivity of results")[0].rstrip() + "\n\n"
        md.write_text(text + sensitivity_markdown(report["term_sensitivity"]))
        data = (
            "SYNTHETIC worlds seeds 0-2; planning dates 6 Oct 2025 and 4 May 2026; 17 products x "
            "13 travel weeks = 221 lots per plan. Budget: 30% of the capital needed to buy every "
            "lot's mean forecast. Risk limit: CVaR95 loss at most 5% of the budget."
        )
        task, limits = "allocation_synthetic", BASE_LIMITS
    else:
        report, _ = run(
            STRESS_WORLDS, STRESS_ORIGINS, "allocation_stress", workers=4, time_limit=60
        )
        report["settings"]["optimiser_time_limit_seconds"] = 60
        report["frontier"] = frontier(STRESS_WORLDS[0], STRESS_ORIGINS[3])
        report["risk_return_frontier"] = risk_return_frontier(
            STRESS_WORLDS[0], STRESS_ORIGINS[3], step_share=0.02
        )
        report["frontier_label"] = f"stress world 0, planning date {STRESS_ORIGINS[3].date()}"
        data = (
            "SYNTHETIC STRESS worlds stress0-stress9 (ml/reports/synthetic_stress.md), six "
            "planning dates Oct 2025 to Aug 2026 (60 plans); 221 lots per plan. Budget and risk "
            "limit as in the base test."
        )
        task, limits = "allocation_stress", STRESS_LIMITS
    text = bench.note(task, QUESTION, data, METRIC, report, _reason(report), limits)
    if report.get("risk_return_frontier"):
        text += "\n" + frontier_markdown(report["risk_return_frontier"], report["frontier_label"])
    bench.write(task, report, text.replace(f"ml/tasks/{task}.py", "engine/backtest.py"))
    bench.index()
    print(json.dumps({"overall": report["overall"], "decision": report["decision"]}, indent=1))


if __name__ == "__main__":
    import sys

    main(sys.argv[1] if len(sys.argv) > 1 else "base")
