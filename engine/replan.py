"""Weekly re-plan: does topping up the plan each week, as bookings arrive, pay? (SYNTHETIC)

Run: uv run python -m engine.replan  (after engine.backtest; about 15-20 min)
Writes ml/reports/replan.json and .md, and adds the policy `milp_cvar_weekly_topup` to
ml/reports/replay.json.

Policies, per world (seeds 0-2) and planning date in engine.backtest:
  milp_cvar: the optimiser's plan at the planning date, kept as is (releases follow the
    contract's release rule, as in every policy).
  milp_cvar_weekly_topup: the same plan, then every week after the planning date, for each lot
    still at least LEAD_MIN days ahead: the plan's demand scenarios are re-weighted by how
    likely each one makes the bookings on the books that week (booked ~ Binomial(scenario
    weekly demand, share usually booked by then), the share from bookings before that week).
    Among the candidates the plan already priced for the lot (same contract and price as held,
    larger quantity; or, for a lot on free sale, any contract at list price) the one with the
    highest re-weighted expected profit replaces the current choice if it adds profit, the
    contract can still be signed, the extra capital fits in the unused budget and the plan's
    CVaR95 loss stays within the limit. Topped-up units cost the original unit cost (ASSUMED:
    the supplier sells more at the same price).
Both are scored on 300 draws of the true demand process and on the path that occurred. Only
information known in each week is used: bookings made before it, and the plan's scenarios.
"""

import json

import numpy as np
import pandas as pd
from scipy.stats import binom

from engine import backtest, plan
from ml import bench, synth

SEEDS = (0, 1, 2)
POLICY = "milp_cvar_weekly_topup"


def _nights(seed: int) -> pd.DataFrame:
    b = synth.load(seed, "bookings")
    return pd.DataFrame(
        {
            "product_key": b["product_key"].to_numpy(),
            "product_type": b["product_type"].to_numpy(),
            "night": b["travel_date"].to_numpy(),
            "booked": b["booked_at"].dt.tz_localize(None).to_numpy(),
            "cancelled": b["cancelled_at"].dt.tz_localize(None).to_numpy(),
        }
    )


def _share_booked(nights: pd.DataFrame, as_of: pd.Timestamp, product_type: str, days: int):
    """Share of finished, kept bookings that were made more than `days` before the night."""
    past = nights[
        (nights["night"] < as_of)
        & nights["cancelled"].isna()
        & (nights["product_type"] == product_type)
    ]
    lead = (past["night"] - past["booked"]).dt.days.to_numpy()
    return float((lead > days).mean()) if len(lead) else 1.0


def _on_books(nights: pd.DataFrame, product: str, week: pd.Timestamp, as_of) -> int:
    mine = nights[
        (nights["product_key"] == product)
        & (nights["night"] >= week)
        & (nights["night"] < week + pd.Timedelta(days=7))
    ]
    live = (mine["booked"] < as_of) & (mine["cancelled"].isna() | (mine["cancelled"] >= as_of))
    return int(live.sum())


def weekly_topup(p: dict, base: list[int], seed: int, origin: pd.Timestamp) -> tuple:
    """Final picks and a log of top-ups (see the module docstring)."""
    lots, cands, profits, scen = p["lots"], p["cands"], p["profits"], p["scen"]
    terms = synth.params(seed)["terms"]
    nights = _nights(seed)
    held = {int(cands.loc[j, "lot"]): j for j in base}
    capital = float(cands.loc[list(held.values()), "capital"].sum())
    total = profits[list(held.values())].sum(axis=0)
    log = []
    as_of = origin + pd.Timedelta(weeks=1)
    while True:
        open_lots = [
            i
            for i, lot in enumerate(lots.table.itertuples())
            if (lot.week - as_of).days >= plan.LEAD_MIN
        ]
        if not open_lots:
            break
        shares = {}
        changes = []
        for i in open_lots:
            lot = lots.table.iloc[i]
            days = (lot["week"] - as_of).days
            key = (lot["product_type"], days)
            if key not in shares:
                shares[key] = _share_booked(nights, as_of, *key)
            booked = _on_books(nights, lot["product_key"], lot["week"], as_of)
            weekly = np.round(scen[:, i, :].sum(axis=1)).astype(int)
            logw = binom.logpmf(booked, weekly, min(max(shares[key], 1e-6), 1.0))
            if not np.isfinite(logw).any():
                continue
            w = np.exp(logw - logw.max())
            w /= w.sum()
            mine = cands[cands["lot"] == i]
            current = held.get(i)
            if current is None:
                options = mine[mine["multiplier"] == 1.0]
                now = 0.0
            else:
                row = cands.loc[current]
                options = mine[
                    (mine["option"] == row["option"])
                    & (mine["multiplier"] == row["multiplier"])
                    & (mine["qty"] > row["qty"])
                ]
                now = float(w @ profits[current])
            options = options[
                [plan.contract_possible(o, lot["week"], as_of, terms) for o in options["option"]]
            ]
            if options.empty:
                continue
            gains = {j: float(w @ profits[j]) - now for j in options.index}
            best = max(gains, key=gains.get)
            if gains[best] > 0:
                changes.append((gains[best], i, best))
        for gain, i, j in sorted(changes, reverse=True):
            current = held.get(i)
            extra = float(cands.loc[j, "capital"]) - (
                float(cands.loc[current, "capital"]) if current is not None else 0.0
            )
            after = total - (profits[current] if current is not None else 0) + profits[j]
            if capital + extra > p["budget"] + 1e-6 or plan.cvar_loss(after) > p["limit"]:
                continue
            held[i], capital, total = j, capital + extra, after
            log.append(
                {
                    "week": str(as_of.date()),
                    "lot_id": cands.loc[j, "lot_id"],
                    "option": cands.loc[j, "option"],
                    "from_qty": None if current is None else int(cands.loc[current, "qty"]),
                    "to_qty": int(cands.loc[j, "qty"]),
                    "extra_capital": round(extra, 2),
                    "reweighted_gain": round(gain, 2),
                }
            )
        as_of += pd.Timedelta(weeks=1)
    return sorted(held.values()), log


def run() -> dict:
    units, replay_policy = [], None
    for seed in SEEDS:
        for origin in backtest.ORIGINS:
            p = backtest.plan_inputs(seed, origin)
            base, _ = backtest._milp(p["cands"], p["profits"], p["budget"], p["limit"])
            final, log = weekly_topup(p, base, seed, origin)
            draws, actual, elasticity = backtest.true_demand(seed, p["lots"], backtest.TRUE_DRAWS)
            row = {"world": str(seed), "origin": str(origin.date()), "top_ups": len(log)}
            for name, picks in (("milp_cvar", base), (POLICY, final)):
                args = (p["cands"], p["lots"])
                true = backtest.evaluate(picks, *args, draws, elasticity, seed, origin)
                path = backtest.evaluate(picks, *args, actual, elasticity, seed, origin)
                row[name] = {
                    "capital": round(float(p["cands"].loc[picks, "capital"].sum()), 2),
                    "true_expected_profit": round(float(true["profit"].mean()), 2),
                    "true_cvar95_loss": round(plan.cvar_loss(true["profit"]), 2),
                    "actual_path_profit": round(float(path["profit"][0]), 2),
                }
            row["log"] = log
            units.append(row)
            if seed == 0 and origin == backtest.ORIGINS[-1]:
                replay_policy = backtest.season_replay(
                    {**p, "picks": {POLICY: final}}, actual, elasticity, seed, origin
                )
            print(
                f"seed {seed} {origin.date()}: {len(log)} top-ups, "
                f"{row['milp_cvar']['true_expected_profit']:,.0f} -> "
                f"{row[POLICY]['true_expected_profit']:,.0f}",
                flush=True,
            )
    diff = np.array(
        [u[POLICY]["true_expected_profit"] - u["milp_cvar"]["true_expected_profit"] for u in units]
    )
    path_diff = np.array(
        [u[POLICY]["actual_path_profit"] - u["milp_cvar"]["actual_path_profit"] for u in units]
    )
    boot = np.random.default_rng(0).choice(diff, (2000, len(diff))).mean(axis=1)
    return {
        "label": "SYNTHETIC",
        "policies": ["milp_cvar", POLICY],
        "units": units,
        "mean_gain_true_expected_profit": round(float(diff.mean()), 2),
        "gain_ci95": [
            round(float(np.quantile(boot, 0.025)), 2),
            round(float(np.quantile(boot, 0.975)), 2),
        ],
        "units_with_gain": int((diff > 0).sum()),
        "mean_gain_actual_path": round(float(path_diff.mean()), 2),
        "replay_policy": replay_policy,
    }


def markdown(r: dict) -> str:
    header = (
        "| World | Planning date | Top-ups | Extra capital (INR m) | Expected profit, plan kept "
        "(INR m) | Expected profit with top-ups | Gain | Path profit, plan kept | Path profit "
        "with top-ups |"
    )
    lines = [
        "# Weekly re-plan (SYNTHETIC)",
        "",
        (
            "Generated by `engine/replan.py`; numbers from `replan.json`. Method in the module "
            "docstring: weekly top-ups of the optimiser's plan, re-weighting its scenarios by "
            "the bookings on the books each week."
        ),
        "",
        header,
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for u in r["units"]:
        a, b = u["milp_cvar"], u[POLICY]
        lines.append(
            f"| {u['world']} | {u['origin']} | {u['top_ups']} | "
            f"{(b['capital'] - a['capital']) / 1e6:.2f} | {a['true_expected_profit'] / 1e6:.2f} | "
            f"{b['true_expected_profit'] / 1e6:.2f} | "
            f"{(b['true_expected_profit'] - a['true_expected_profit']) / 1e6:+.2f} | "
            f"{a['actual_path_profit'] / 1e6:.2f} | {b['actual_path_profit'] / 1e6:.2f} |"
        )
    low, high = r["gain_ci95"]
    verdict = "different from zero" if low > 0 or high < 0 else "not distinguishable from zero"
    lines += [
        "",
        (
            f"Mean gain in true expected profit: INR "
            f"{r['mean_gain_true_expected_profit'] / 1e6:+.2f}m per plan (95% bootstrap interval "
            f"over the {len(r['units'])} plans: {low / 1e6:+.2f}m to {high / 1e6:+.2f}m; "
            f"{verdict}). Gain on the path that occurred: INR "
            f"{r['mean_gain_actual_path'] / 1e6:+.2f}m per plan. Plans with a gain: "
            f"{r['units_with_gain']} of {len(r['units'])}."
        ),
        "",
        "## Limits",
        "",
        (
            "- Top-ups assume the supplier sells more units at the original unit cost; in "
            "practice late top-ups usually cost more."
        ),
        (
            "- The re-plan only adds or enlarges contracts; cutting back is left to the "
            "contract's release rule, and prices are not changed (repricing is not simulated)."
        ),
        "- Scenarios are the planning-date scenarios re-weighted, not a fresh forecast each week.",
        "- Six plans (three worlds x two dates) is a small sample.",
        (
            "- The planning-date plan already spends almost all of the budget, so top-ups can "
            "only use what is left; with a separate top-up budget the answer could differ."
        ),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    r = run()
    replay_policy = r.pop("replay_policy")
    (bench.REPORTS / "replan.json").write_text(json.dumps(r, indent=2) + "\n")
    (bench.REPORTS / "replan.md").write_text(markdown(r))
    path = bench.REPORTS / "replay.json"
    replay = json.loads(path.read_text())
    added = {s["week_start"]: s["policies"][POLICY] for s in replay_policy["weeks"]}
    for state in replay["weeks"]:
        if state["week_start"] in added:
            state["policies"][POLICY] = added[state["week_start"]]
    replay["note"] = (
        "SYNTHETIC. Profit is incremental over free sale, recognised in the travel week. Releases "
        f"follow the rule in engine/plan.py. {POLICY} (engine/replan.py) adds weekly top-ups to "
        "milp_cvar; its capital_committed counts top-ups from the start of the season."
    )
    path.write_text(json.dumps(replay, indent=2, default=str) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k != "units"}, indent=1))


if __name__ == "__main__":
    main()
