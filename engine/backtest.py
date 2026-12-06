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
    rng = np.random.default_rng(1000 + seed)
    shape = synth.ASSUMED["demand_gamma_shape"]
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
    shock_sd = synth.ASSUMED["destination_week_shock_sd"]
    shock = np.exp(rng.normal(0, shock_sd, (draws, len(uniques))))[:, codes][:, :, None]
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


def plan_all(seed, origin, cost_factor: float = 1.0):
    lots = plan.build_lots(seed, origin)
    risk = plan.disruption_risk(seed, origin)
    scen = plan.scenarios(lots, risk=risk, seed=seed)
    cands, profits = plan.candidates(seed, origin, lots, scen, cost_factor)
    need = cands[(cands["level"] == 1.0) & (cands["multiplier"] == 1.0)]
    budget = BUDGET_SHARE * need.groupby("lot")["capital"].min().sum()
    limit = RISK_SHARE * budget
    seconds, picks = {}, {}
    policies = {
        "last_year_growth": lambda: plan.policy_last_year(cands, lots, budget, seed),
        "mean_forecast": lambda: plan.policy_mean_forecast(cands, lots, budget),
        "greedy": lambda: plan.policy_greedy(cands, budget),
        "newsvendor": lambda: plan.policy_newsvendor(cands, budget),
        "milp_cvar": lambda: plan.optimise(cands, profits, budget, limit),
    }
    for name, policy in policies.items():
        with bench.timer(seconds, name):
            picks[name] = policy()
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
    }


def _capital(cands, chosen) -> float:
    return float(cands.loc[chosen, "capital"].sum()) if chosen else 0.0


def run() -> dict:
    rows, seconds_all, replay_inputs, coverage = [], {}, None, []
    for seed in SEEDS:
        for origin in ORIGINS:
            p = plan_all(seed, origin)
            for k, v in p["seconds"].items():
                seconds_all[k] = seconds_all.get(k, 0) + v
            draws, actual, elasticity = true_demand(seed, p["lots"], TRUE_DRAWS)
            inside = (actual[0] >= p["lots"].p10) & (actual[0] <= p["lots"].p90)
            coverage.append(
                {
                    "seed": seed,
                    "origin": str(origin.date()),
                    "share_lot_nights_inside_p10_p90": float(inside.mean()),
                }
            )
            for name, chosen in p["picks"].items():
                planned = p["profits"][chosen].sum(axis=0) if chosen else np.zeros(plan.SCENARIOS)
                true = summary(
                    evaluate(chosen, p["cands"], p["lots"], draws, elasticity, seed, origin),
                    _capital(p["cands"], chosen),
                )
                real = evaluate(chosen, p["cands"], p["lots"], actual, elasticity, seed, origin)
                rows.append(
                    {
                        "model": name,
                        "seed": seed,
                        "origin": str(origin.date()),
                        "budget": p["budget"],
                        "risk_limit_cvar95": p["limit"],
                        "lots_bought": len(chosen),
                        "planned_expected_profit": float(planned.mean()),
                        "planned_cvar95_loss": plan.cvar_loss(planned),
                        **{f"true_{k}": v for k, v in true.items()},
                        "actual_path_profit": float(real["profit"][0]),
                        "breaches_risk_limit": bool(true["cvar95_loss"] > p["limit"]),
                    }
                )
            if seed == 0 and origin == ORIGINS[-1]:
                replay_inputs = (p, actual, elasticity)
            print(f"backtest: seed {seed} origin {origin.date()} done", flush=True)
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
            "actual_path_profit": float(part["actual_path_profit"].mean()),
            "risk_limit_breaches": int(part["breaches_risk_limit"].sum()),
        }
    report = {
        "task": "allocation_synthetic",
        "synthetic": True,
        "deciding_metric": "expected incremental profit over free sale (INR) under the true "
        "demand process, per seed and planning date; CVaR95 loss reported against the limit",
        "unit_of_comparison": ["seed", "origin"],
        "settings": {
            "seeds": list(SEEDS),
            "origins": [str(o.date()) for o in ORIGINS],
            "budget_share": BUDGET_SHARE,
            "risk_share_of_budget": RISK_SHARE,
            "true_draws": TRUE_DRAWS,
            "planning_scenarios": plan.SCENARIOS,
            "weeks": plan.WEEKS,
            "lead_min_days": plan.LEAD_MIN,
            "assumed": plan.ASSUMED,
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
    report["frontier"], report["terms_sensitivity"] = frontier_and_sensitivity()
    p, actual, elasticity = replay_inputs
    report["disruption_risk_seed0"] = p["risk"]
    OUT.mkdir(parents=True, exist_ok=True)
    plan_table(p).to_parquet(OUT / "plan_seed0.parquet", index=False)
    replay = season_replay(p, actual, elasticity, 0, ORIGINS[-1])
    (bench.REPORTS / "replay.json").write_text(json.dumps(replay, indent=2, default=str) + "\n")
    return report


def frontier_and_sensitivity():
    """Seed 0, latest planning date: optimiser results across budgets and risk limits, and the
    effect of 5% dearer contract terms on greedy and the optimiser."""
    seed, origin = 0, ORIGINS[-1]
    p = plan_all(seed, origin)
    draws, _, elasticity = true_demand(seed, p["lots"], TRUE_DRAWS)
    points = []
    for budget_share in (0.1, 0.2, 0.3, 0.5):
        budget = p["budget"] / BUDGET_SHARE * budget_share
        for risk_share in (0.01, 0.025, 0.05, 0.1, None):
            limit = None if risk_share is None else risk_share * budget
            chosen = plan.optimise(p["cands"], p["profits"], budget, limit, time_limit=60)
            planned = p["profits"][chosen].sum(axis=0) if chosen else np.zeros(plan.SCENARIOS)
            true = summary(
                evaluate(chosen, p["cands"], p["lots"], draws, elasticity, seed, origin),
                _capital(p["cands"], chosen),
            )
            points.append(
                {
                    "budget": budget,
                    "risk_limit_cvar95": limit,
                    "planned_expected_profit": float(planned.mean()),
                    "planned_cvar95_loss": plan.cvar_loss(planned),
                    **true,
                }
            )
    sensitivity = {}
    for factor in (1.0, 1.05):
        q = plan_all(seed, origin, factor)
        sensitivity[f"contract_costs_x{factor}"] = {
            name: summary(
                evaluate(q["picks"][name], q["cands"], q["lots"], draws, elasticity, seed, origin),
                _capital(q["cands"], q["picks"][name]),
            )
            for name in ("greedy", "newsvendor", "milp_cvar")
        }
    return points, sensitivity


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
            )
            days = synth.ASSUMED["terms"][row["option"]]["release_days_before"]
            entries.append(
                {
                    "policy": name,
                    "week": lot["week"],
                    "release_week": lot["week"] - pd.Timedelta(days=days) if days else pd.NaT,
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


LIMITS = [
    (
        "SYNTHETIC world: contract terms, the free-sale cost share and the assumption that lot "
        "units come on top of free-sale capacity are assumptions "
        "(ml/reports/synthetic_assumptions.md). Profit levels depend on them; the terms "
        "sensitivity in the JSON shows by how much."
    ),
    (
        "One plan per planning date. The weekly re-plan (top up, reprice) is not simulated; the "
        "release rule is the only in-season action."
    ),
    (
        "Planning scenarios include disruption risk estimated from past events; the true process "
        "also contains events the planner could not see."
    ),
    (
        "Six units (3 seeds x 2 planning dates) give wide intervals; differences inside them are "
        "not claimed."
    ),
    (
        "Under these assumptions no policy lost money in the worst 5% of true-process draws, so "
        "the CVaR limit did not bind and the frontier is flat in the risk limit (it moves with "
        "budget). The optimiser's lead comes from choosing contract, quantity and price jointly "
        "across lots, not from risk control. A harsher stress world is needed to show the risk "
        "limit at work."
    ),
]


def main() -> None:
    report = run()
    d, o = report["decision"], report["overall"]
    c = o[d["chosen"]]
    reason = (
        f"`{d['chosen']}` is chosen by the rule (highest expected incremental profit: "
        f"`{d['best']}`). Under the true process it earns {c['mean'] / 1e6:.1f}m INR per plan "
        f"on {c['capital'] / 1e6:.1f}m capital, CVaR95 loss {c['cvar95_loss'] / 1e6:.1f}m, "
        f"risk-limit breaches in {c['risk_limit_breaches']} of 6 units. Expected profit of the "
        "others (m INR): "
        + ", ".join(f"{m} {o[m]['mean'] / 1e6:.1f}" for m in ORDER if m != d["chosen"])
        + "."
    )
    text = bench.note(
        "allocation_synthetic",
        "Given a maximum budget, which lots should be bought, on which contract, in what "
        "quantity and at what price, so that profit over free sale is highest without an "
        "unacceptable bad tail?",
        "SYNTHETIC worlds seeds 0-2; planning dates 6 Oct 2025 and 4 May 2026; 17 products x 13 "
        "travel weeks = 221 lots per plan. Budget: 30% of the capital needed to buy every lot's "
        "mean forecast. Risk limit: CVaR95 loss at most 5% of the budget.",
        "Expected incremental profit over free sale (INR) under the true demand process, per "
        "seed and planning date (higher is better); CVaR95, unsold and missed demand reported.",
        report,
        reason,
        LIMITS,
    )
    bench.write(
        "allocation_synthetic",
        report,
        text.replace("ml/tasks/allocation_synthetic.py", "engine/backtest.py"),
    )
    bench.index()
    print(json.dumps({"overall": o, "decision": d}, indent=1))


if __name__ == "__main__":
    main()
