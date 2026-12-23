"""Engine for the backend: every screen's data, from the models.

Returns plain JSON-serialisable dicts (ISO date strings; money in INR for the synthetic world and
in the uploaded currency after `rebuild`) shaped like the response models in contracts/api.yaml,
so the backend can wrap them with `Model.model_validate(...)` without this package importing
backend code. Every response carries `source`: "synthetic" (the simulated world), "uploaded"
(after `rebuild`) or "reports" (model leaderboards, which mix real and synthetic tasks, each
labelled).

All functions read one planning context: lots, demand scenarios, contract candidates with their
scenario profits, contract terms, the release rule, bookings and the current plan. The synthetic
context comes from `engine.backtest` (data/processed/engine/plan_seed0.parquet and
ml/reports/allocation_synthetic.json); `rebuild(dataset_id)` replaces it with one built from an
upload (engine/upload.py). Synthetic contract terms are assumptions
(ml/reports/synthetic_assumptions.md).
"""

import itertools
import json
import threading
import time
from functools import cache, wraps
from pathlib import Path

import numpy as np
import pandas as pd

from engine import backtest, plan
from ml import synth
from ml.data import canonical

ROOT = Path(__file__).resolve().parents[1]
PLAN = backtest.OUT / "plan_seed0.parquet"
REPORTS = ROOT / "ml" / "reports"
REPORT = REPORTS / "allocation_synthetic.json"
UPLOADS = ROOT / "data" / "processed" / "uploads"
SEED, ORIGIN = 0, backtest.ORIGINS[-1]
PACE_HISTORY_WEEKS = 8  # booked-to-date history shown before the as-of date
ALLOCATE_SECONDS = 8.0  # solver time limit for interactive calls
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
RELEASE_DUE_DAYS = 14
ASSUMPTIONS = "ml/reports/synthetic_assumptions.md"
RELEASE_CHOICES = (7, 14, 21, 30, 45, 60)
MIN_PRICE_NIGHTS = 60
MAX_OFFERS = 12
FARE_MOVE = 0.03  # median fare move that counts as a rise or fall
EXPLAIN_GROUPS = {
    "calendar": ("Season and day of week", ("dow", "month", "doy")),
    "holidays": ("Public holidays near these nights", ("holiday",)),
    "level": ("Last year's level and the last 4 weeks", ("ly_final", "recent_level")),
    "pace": ("Bookings already on the books", ("on_books", "on_books_vs_ly", "lead")),
    "market": ("This market's usual size", ("series",)),
}
SENSITIVITY_PARAMETERS = {
    "unit_cost": "contract unit costs",
    "free_sale_cost_share": "free-sale cost share",
    "release_days": "release days before travel",
}
PRICE_GRID = (0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15)


def _money(x: float) -> float:
    return round(float(x), 2)


def _date(value) -> str | None:
    return None if value is None or pd.isna(value) else str(pd.Timestamp(value).date())


def _reasons(row) -> list[str]:
    if row["option"] == "free_sale":
        return ["No contract earns more than free sale after risk; keep selling on free sale."]
    out = [
        f"Expected profit over free sale: {row['expected_profit']:,.0f}.",
        (
            f"Median weekly demand {row['demand_p50']:.0f} units against "
            f"{row['qty_per_night'] * 7} units bought."
        ),
    ]
    if row["multiplier"] != 1.0:
        out.append(
            f"Price set at {row['multiplier']:.0%} of list (estimated elasticity "
            f"{row['elasticity_est']:.2f})."
        )
    if row["option"] in ("releasable_allotment", "air_series"):
        out.append("Units can be returned at the release date if bookings run below plan.")
    return out


def _summary(profit: np.ndarray) -> dict:
    return {
        "expected_profit": _money(profit.mean()),
        "profit_p50": _money(np.median(profit)),
        "prob_loss": round(float((profit < 0).mean()), 4),
        "cvar95_loss": _money(plan.cvar_loss(profit)),
    }


class ModelEngine:
    """Implements the backend's Engine interface and the extra screens' functions."""

    def __init__(self, plan_path: Path = PLAN, report_path: Path = REPORT):
        self.source = "synthetic"
        self.plan = pd.read_parquet(plan_path)
        self.report = json.loads(report_path.read_text())
        self.unit = next(
            r
            for r in self.report["by_unit"]
            if r["model"] == "milp_cvar"
            and str(r["seed"]) == str(SEED)
            and r["origin"] == str(ORIGIN.date())
        )
        self.as_of = ORIGIN
        self._ctx = None  # built on first use (planning inputs take ~20 s cold)
        self.dataset_id = None
        self._curves, self._by_series = {}, (None, {})  # booking curves, nights by product
        self._explain = None  # (context, p50 model, forecast panel) for explain()

    # ----- context -----------------------------------------------------------------------------
    def ctx(self) -> dict:
        if self._ctx is None:
            with _BUILD:  # concurrent first requests wait for one build instead of each building
                if self._ctx is None:
                    self._ctx = _synthetic_context(self.plan)
        return self._ctx

    def _lot_profit(
        self,
        i,
        option,
        qty,
        multiplier,
        unit_cost,
        terms=None,
        scen=None,
        elasticity=None,
        fs_share=None,
    ) -> dict:
        ctx = self.ctx()
        lot = ctx["lots"].table.iloc[i]
        terms = terms or ctx["terms_by_lot"][lot["lot_id"]].get(option)
        share = None
        if terms and terms["release_days_before"] is not None:
            share = ctx["release_share"](lot["product_type"], int(terms["release_days_before"]))
        if elasticity is None:
            elasticity = -1.0 if pd.isna(lot["elasticity_est"]) else float(lot["elasticity_est"])
        return plan.lot_profit(
            (ctx["scen"] if scen is None else scen)[:, i, :],
            ctx["lots"].price[i],
            int(lot["capacity"]),
            elasticity,
            option,
            int(qty),
            float(multiplier),
            float(unit_cost),
            share,
            np.random.default_rng(i),
            terms,
            ctx["fs_share"] if fs_share is None else fs_share,
        )

    def _held(self) -> list[int]:
        return list(self.ctx()["picks"])

    def _lot_index(self, position_id: str) -> int | None:
        table = self.ctx()["lots"].table
        match = np.flatnonzero(table["lot_id"].to_numpy() == position_id)
        return int(match[0]) if len(match) else None

    def _terms(self, lot_id: str, option: str) -> dict | None:
        if self.source == "synthetic":
            return synth.params(SEED)["terms"].get(option)
        return self.ctx()["terms_by_lot"].get(lot_id, {}).get(option)

    # ----- portfolio, positions, radar (shapes unchanged) --------------------------------------
    def _position(self, row) -> dict:
        week = pd.Timestamp(row["week"])
        terms = self._terms(row["lot_id"], row["option"])
        days = None if terms is None else terms["release_days_before"]
        return {
            "id": row["lot_id"],
            "product": row["product_type"],
            "destination": row["destination"],
            "name": f"{row['product_key'].split(':')[0]}, week of {week.date()}",
            "product_key": row["product_key"],
            "week_start": str(week.date()),
            "travel_start": str(week.date()),
            "travel_end": str((week + pd.Timedelta(days=7)).date()),
            "verdict": "recommend",
            "instrument": row["option"],
            "units": int(row["qty_per_night"]) * 7,
            "unit_cost": _money(row["unit_cost"]),
            "sell_price": _money(row["price"] * row["multiplier"]),
            "capital": _money(row["capital"]),
            "incremental_profit": _money(row["expected_profit"]),
            "downside": _money(row["cvar95_loss"]),
            "demand": {
                "p10": round(float(row["demand_p10"]), 1),
                "p50": round(float(row["demand_p50"]), 1),
                "p90": round(float(row["demand_p90"]), 1),
            },
            "release_by": _date(week - pd.Timedelta(days=days)) if days is not None else None,
            "reasons": _reasons(row),
            "missing_data": [],
        }

    def portfolio(self) -> dict:
        bought = self.plan[self.plan["option"] != "free_sale"].sort_values(
            "expected_profit", ascending=False
        )
        if self.source == "synthetic":
            budget = self.unit["budget"]
            expected = self.unit["planned_expected_profit"]
            downside = self.unit["planned_cvar95_loss"]
        else:
            ctx = self.ctx()
            picks = ctx["picks"]
            profit = ctx["profits"][picks].sum(axis=0) if picks else np.zeros(1)
            budget, expected, downside = ctx["budget"], profit.mean(), plan.cvar_loss(profit)
        return {
            "source": self.source,
            "as_of": str(self.as_of.date()),
            "budget": _money(budget),
            "capital": _money(bought["capital"].sum()),
            "incremental_profit": _money(expected),
            "downside": _money(max(0.0, downside)),
            "positions": [self._position(r) for _, r in bought.iterrows()],
        }

    def position(self, position_id: str) -> dict | None:
        match = self.plan[self.plan["lot_id"] == position_id]
        if match.empty:
            return None
        row = match.iloc[0]
        return {"source": self.source, "position": self._position(row), "pace": self._pace(row)}

    def _pace(self, row) -> list[dict]:
        """Booking pace for the lot's week, in units over its 7 nights.

        `booked`: units on the books at that point (bookings made before it, net of
        cancellations made before it), for every point up to the as-of date. `forecast`:
        weekly net demand quantiles times the share usually booked by then, from the as-of date
        on. Both are present at the as-of date, so the lines join.
        """
        curve = self._booking_curve(row["product_type"])
        week = pd.Timestamp(row["week"])
        days_out = (week - self.as_of).days
        books = self._week_nights(row["product_key"], week)
        history = days_out + 7 * PACE_HISTORY_WEEKS
        points = []
        for days in sorted(set(range(history // 7 * 7, -1, -7)) | {days_out}, reverse=True):
            when = week - pd.Timedelta(days=days)
            point = {"days_before": days, "booked": None, "forecast": None}
            if when <= self.as_of:
                point["booked"] = float(_on_books(books, when))
            if days <= days_out:
                point["forecast"] = {
                    q: round(float(row[f"demand_{q}"]) * curve(days), 1)
                    for q in ("p10", "p50", "p90")
                }
            points.append(point)
        return points

    def _all_nights(self) -> pd.DataFrame:
        return _nights() if self.source == "synthetic" else self.ctx()["nights"]

    def _booking_curve(self, product_type: str):
        nights = self._all_nights()
        key = (id(nights), self.as_of, product_type)  # new nights or as-of date: recompute
        if key not in self._curves:
            self._curves[key] = self._make_curve(nights, product_type)
        return self._curves[key]

    def _make_curve(self, nights: pd.DataFrame, product_type: str):
        past = nights[(nights["night"] < self.as_of) & nights["cancel_date"].isna()]
        if "product_type" in past:
            past = past[past["product_type"] == product_type]
        lead = np.sort((past["night"] - past["booking_date"]).dt.days.to_numpy())
        if not len(lead):
            return lambda days: 1.0
        return lambda days: float(1 - np.searchsorted(lead, days, side="right") / len(lead))

    def _week_nights(self, product_key: str, week: pd.Timestamp) -> pd.DataFrame:
        nights = self._all_nights()
        if self._by_series[0] is not nights:  # group once per nights table
            self._by_series = (nights, dict(tuple(nights.groupby("series", sort=False))))
        mine = self._by_series[1].get(product_key, nights.iloc[:0])
        return mine[(mine["night"] >= week) & (mine["night"] < week + pd.Timedelta(days=7))]

    def opportunities(self, product: str) -> dict:
        """Demand against bookable supply per destination and week.

        pressure: median gross weekly demand (before cancellations, which is what uses up
        capacity) divided by bookable supply (capacity x 7 nights), summed over the products.
        It is below 1 for most weeks because synthetic capacity is 1.5 x base demand; sell-outs
        happen on peak nights, which `sellout_risk` shows: the average over products of the
        share of scenarios in which at least one night of the week sells out.
        """
        part = self.plan[self.plan["product_type"] == product]
        grouped = part.groupby(["destination", "week"]).agg(
            demand=("gross_demand_p50", "sum"),
            capacity=("capacity", "sum"),
            sellout_risk=("sellout_risk", "mean"),
        )
        cells = [
            {
                "destination": destination,
                "week_start": str(pd.Timestamp(week).date()),
                "pressure": round(float(r["demand"] / (r["capacity"] * 7)), 3),
                "sellout_risk": round(float(r["sellout_risk"]), 3),
            }
            for (destination, week), r in grouped.iterrows()
        ]
        return {"source": self.source, "product": product, "cells": cells}

    # ----- allocation --------------------------------------------------------------------------
    def allocate(self, budget: float, time_limit: float = ALLOCATE_SECONDS) -> dict:
        """Re-solve the portfolio for a budget (CVaR95 limit: RISK_SHARE of it). If the solver
        stops at `time_limit` the best plan found is returned and `solver.cut_short` is true."""
        start = time.perf_counter()
        ctx = self.ctx()
        cands, profits = ctx["cands"], ctx["profits"]
        limit = backtest.RISK_SHARE * budget
        chosen, info = _solve(cands, profits, budget, limit, time_limit)
        picked = cands.loc[chosen]
        profit = profits[chosen].sum(axis=0) if chosen else np.zeros(profits.shape[1])
        capital = float(picked["capital"].sum())
        binding = []
        if capital > 0.99 * budget:
            binding.append("budget")
        if chosen and plan.cvar_loss(profit) > 0.99 * limit:
            binding.append("risk limit (CVaR95)")
        positive = set(cands.loc[cands["expected_profit"] > 0, "lot_id"])
        return {
            "source": self.source,
            "method": "mixed-integer optimiser with CVaR95 limit (HiGHS)",
            "budget": _money(budget),
            "capital": _money(capital),
            "incremental_profit": _money(profit.mean()),
            "selected": picked["lot_id"].tolist(),
            "left_out": sorted(positive - set(picked["lot_id"])),
            "risk_limit": _money(limit),
            "downside": _money(max(0.0, plan.cvar_loss(profit))),
            "binding": binding,
            "lines": _lines(picked),
            "frontier": self.report.get("frontier", []) if self.source == "synthetic" else [],
            "solver": {**info, "seconds": round(time.perf_counter() - start, 2)},
        }

    # ----- reports -----------------------------------------------------------------------------
    def replay(self) -> dict:
        """Season replay states from ml/reports/replay.json (written by engine/backtest.py).

        Format: {"source": "synthetic", "seed", "planning_date", "note", "weeks": [{
        "week_start": "YYYY-MM-DD", "events": [{"destination", "kind", "announced_at"}],
        "policies": {<policy>: {"cumulative_profit" (INR, incremental over free sale,
        recognised in the travel week), "units_held", "units_released", "units_unsold",
        "capital_committed" (INR), "releases_due_next_2_weeks"}}}]}. Policies:
        last_year_growth, mean_forecast, greedy, newsvendor, milp_cvar, and
        milp_cvar_weekly_topup (engine/replan.py: milp_cvar plus weekly top-ups) once
        `uv run python -m engine.replan` has run.
        """
        data = json.loads((REPORTS / "replay.json").read_text())
        return {"source": "synthetic", **{k: v for k, v in data.items() if k != "synthetic"}}

    def replan(self) -> dict:
        """Does re-planning each week pay? From ml/reports/replan.json (engine/replan.py):
        per world and planning date, the optimiser's plan kept against the same plan with weekly
        top-ups as bookings arrive, on the true process and on the path that occurred, with
        the mean gain and its 95% bootstrap interval. SYNTHETIC."""
        path = REPORTS / "replan.json"
        if not path.exists():
            return {"source": "synthetic", "error": "run `uv run python -m engine.replan`"}
        return {"source": "synthetic", **json.loads(path.read_text())}

    def pledges(self) -> dict:
        """Agent demand pledges: forecast accuracy with and without a soft-pledge input, from
        ml/reports/pledges.json (ml/pledges.py). SYNTHETIC; pledge behaviour ASSUMED."""
        path = REPORTS / "pledges.json"
        if not path.exists():
            return {"source": "synthetic", "error": "run `uv run python -m ml.pledges`"}
        return {"source": "synthetic", **json.loads(path.read_text())}

    def models(self) -> dict:
        """Leaderboards from the selection step (ml/reports/leaderboard.json), one per task and
        dataset, with chosen model, scores, intervals and the decision note's reason."""
        board = json.loads((REPORTS / "leaderboard.json").read_text())
        keys = (
            "task",
            "dataset",
            "deciding_metric",
            "higher_is_better",
            "units_scored",
            "coverage_target",
            "coverage_guard",
            "rule_choice",
            "best",
            "champion",
            "previous_champion",
            "promotion",
            "models",
            "data_fingerprint",
            "seed",
        )
        tasks = []
        for key, entry in board["entries"].items():
            note = _note_for(entry["task"], entry["dataset"])
            tasks.append(
                {
                    "key": key,
                    "source": "synthetic" if entry["synthetic"] else "real data",
                    **{k: entry[k] for k in keys},
                    "reason": _section(note, "Reason"),
                    "limits": [
                        line[2:]
                        for line in _section(note, "Limits").splitlines()
                        if line.startswith("- ")
                    ],
                }
            )
        return {"source": "reports", "rule": board["rule"], "tasks": tasks}

    # ----- 1. disruption stress test -----------------------------------------------------------
    def stress(
        self,
        destination: str,
        starts_on: str,
        ends_on: str,
        demand_shock: float,
        kind: str = "disruption",
    ) -> dict:
        """Re-score every held position under a demand shock.

        `demand_shock` multiplies demand on the affected nights (0.6 = 40% less demand) for lots
        in `destination` with nights between `starts_on` and `ends_on` (ISO dates). Positions are
        re-scored on the same scenarios. Action per position:
          "release": a releasable contract whose release date is still ahead, where returning
            units raises expected profit under the shock (units to return are given);
          "resell": a contract that can no longer be released and is expected to lose money
            under the shock (sell the excess through other channels before travel);
          "hold": otherwise.
        """
        if demand_shock < 0:
            raise ValueError("demand_shock must be >= 0 (a multiplier: 0.6 = 40% less demand)")
        start_clock = time.perf_counter()
        ctx = self.ctx()
        lots, cands = ctx["lots"], ctx["cands"]
        start, end = pd.Timestamp(starts_on), pd.Timestamp(ends_on)
        scen = ctx["scen"].copy()
        hit = set()
        for i, lot in enumerate(lots.table.itertuples()):
            if lot.destination != destination:
                continue
            nights = pd.date_range(lot.week, periods=7)
            mask = (nights >= start) & (nights <= end)
            if mask.any():
                scen[:, i, mask] = np.round(scen[:, i, mask] * demand_shock)
                hit.add(i)
        n = scen.shape[0]
        total_before, total_after = np.zeros(n), np.zeros(n)
        positions = []
        for idx in self._held():
            row = cands.loc[idx]
            i = int(row["lot"])
            lot = lots.table.iloc[i]
            before = ctx["profits"][idx]
            after = before
            if i in hit:
                after = self._lot_profit(
                    i, row["option"], row["qty"], row["multiplier"], row["unit_cost"], scen=scen
                )["profit"]
            total_before += before
            total_after += after
            terms = ctx["terms_by_lot"][row["lot_id"]].get(row["option"])
            days = None if terms is None else terms["release_days_before"]
            release_by = None if days is None else lot["week"] - pd.Timedelta(days=days)
            action, reason, release_units = "hold", "Not affected by the event.", 0
            if i in hit:
                reason = (
                    f"Expected profit moves from {before.mean():,.0f} to {after.mean():,.0f}; "
                    "holding is still the best option."
                )
                if release_by is not None and release_by > self.as_of:
                    same = cands[
                        (cands["lot"] == i)
                        & (cands["option"] == row["option"])
                        & (cands["multiplier"] == row["multiplier"])
                        & (cands["qty"] <= row["qty"])
                    ]
                    options = {
                        j: self._lot_profit(
                            i,
                            row["option"],
                            cands.loc[j, "qty"],
                            row["multiplier"],
                            row["unit_cost"],
                            scen=scen,
                        )["profit"].mean()
                        for j in same.index
                    }
                    best = max(options, key=options.get)
                    if cands.loc[best, "qty"] < row["qty"] and options[best] > after.mean():
                        release_units = int(row["qty"] - cands.loc[best, "qty"]) * 7
                        action = "release"
                        reason = (
                            f"Return {release_units} units by {release_by.date()}: expected "
                            f"profit rises from {after.mean():,.0f} to {options[best]:,.0f} "
                            "under the shock."
                        )
                elif after.mean() < 0:
                    action = "resell"
                    reason = (
                        "The contract can no longer be released and is expected to lose "
                        f"{-after.mean():,.0f} under the shock; resell the excess units through "
                        "other channels before travel."
                    )
            positions.append(
                {
                    "id": row["lot_id"],
                    "product": lot["product_type"],
                    "destination": lot["destination"],
                    "week_start": str(lot["week"].date()),
                    "units": int(row["qty"]) * 7,
                    "affected": i in hit,
                    "expected_profit_before": _money(before.mean()),
                    "expected_profit_after": _money(after.mean()),
                    "profit_p50_before": _money(np.median(before)),
                    "profit_p50_after": _money(np.median(after)),
                    "prob_loss_before": round(float((before < 0).mean()), 4),
                    "prob_loss_after": round(float((after < 0).mean()), 4),
                    "release_by": _date(release_by),
                    "recommended_action": action,
                    "release_units": release_units,
                    "reason": reason,
                }
            )
        before_s, after_s = _summary(total_before), _summary(total_after)
        exposed = [j for j in self._held() if int(cands.loc[j, "lot"]) in hit]
        return {
            "source": self.source,
            "event": {
                "kind": kind,
                "destination": destination,
                "starts_on": starts_on,
                "ends_on": ends_on,
                "demand_shock": demand_shock,
            },
            "as_of": str(self.as_of.date()),
            "lots_hit": sorted(lots.table.iloc[i]["lot_id"] for i in hit),
            "exposed_capital": _money(cands.loc[exposed, "capital"].sum()) if exposed else 0.0,
            "positions": positions,
            "portfolio_before": before_s,
            "portfolio_after": after_s,
            "cvar95_change": _money(after_s["cvar95_loss"] - before_s["cvar95_loss"]),
            "seconds": round(time.perf_counter() - start_clock, 2),
        }

    # ----- 2. contract-term value --------------------------------------------------------------
    def term_value(self, position_id: str) -> dict:
        """Each contract this lot could be bought on, scored on the same scenarios at the
        position's quantity and price: free sale, a releasable allotment at each release-days
        choice, a guaranteed block, an air series at each release-days choice, and a direct
        contract (not modelled). `value_vs_chosen` is the change in expected profit against the
        position's current contract; rows of one instrument that differ only in release days
        give the value of an earlier or later release date. Synthetic contract terms are
        assumptions: see ml/reports/synthetic_assumptions.md.
        """
        ctx = self.ctx()
        i = self._lot_index(position_id)
        if i is None:
            return {"source": self.source, "position_id": position_id, "error": "unknown lot"}
        lot = ctx["lots"].table.iloc[i]
        held = [j for j in self._held() if int(ctx["cands"].loc[j, "lot"]) == i]
        if held:
            row = ctx["cands"].loc[held[0]]
            qty, mult, chosen = int(row["qty"]), float(row["multiplier"]), row["option"]
        else:
            qty = max(1, round(float(np.nanmean(ctx["lots"].p50[i]))))
            mult, chosen = 1.0, None
        rows = [
            {
                "instrument": "free_sale",
                "modelled": True,
                "unit_cost": _money(ctx["fs_share"] * float(np.mean(ctx["lots"].price[i]))),
                "release_days_before": None,
                "cancellation_terms": "no commitment; each unit bought when sold",
                "current_terms": chosen is None,
                **_summary(self._lot_profit(i, "free_sale", 0, mult, 0.0)["profit"]),
            }
        ]
        for option, base in ctx["terms_by_lot"][lot["lot_id"]].items():
            choices = [base["release_days_before"]]
            if base["release_days_before"] is not None:
                choices = sorted(set(RELEASE_CHOICES) | {base["release_days_before"]})
            for days in choices:
                if days is not None and lot["week"] - pd.Timedelta(days=days) <= self.as_of:
                    continue
                terms = {**base, "release_days_before": days}
                profit = self._lot_profit(i, option, qty, mult, base["unit_cost"], terms)["profit"]
                rows.append(
                    {
                        "instrument": option,
                        "modelled": True,
                        "unit_cost": _money(base["unit_cost"]),
                        "release_days_before": days,
                        "release_by": None
                        if days is None
                        else _date(lot["week"] - pd.Timedelta(days=days)),
                        "cancellation_terms": "no release; every unit is paid"
                        if days is None
                        else f"unsold units can be returned up to {days} days before travel; "
                        f"{base['refund_after_release']:.0%} refund on units unsold after that",
                        "pay_share_upfront": base["pay_share_upfront"],
                        "current_terms": option == chosen and days == base["release_days_before"],
                        **_summary(profit),
                    }
                )
        direct = self._direct_terms(i)
        if direct is None:
            rows.append(
                {
                    "instrument": "direct_contract",
                    "modelled": False,
                    "note": "not modelled: direct contracts are modelled for hotels only, and "
                    "on uploads only when supplier_terms include one",
                }
            )
        else:
            profit = self._lot_profit(i, "direct_contract", qty, mult, direct["unit_cost"], direct)[
                "profit"
            ]
            rows.append(
                {
                    "instrument": "direct_contract",
                    "modelled": True,
                    "unit_cost": _money(direct["unit_cost"]),
                    "release_days_before": None,
                    "release_by": None,
                    "cancellation_terms": "no release; at least "
                    f"{direct['min_take_share']:.0%} of the committed units are paid even if "
                    "unsold",
                    "pay_share_upfront": direct["pay_share_upfront"],
                    "min_take_share": direct["min_take_share"],
                    "current_terms": False,
                    **_summary(profit),
                }
            )
        chosen_row = next(r for r in rows if r.get("current_terms"))
        for r in rows:
            if r.get("modelled"):
                r["value_vs_chosen"] = _money(r["expected_profit"] - chosen_row["expected_profit"])
        return {
            "source": self.source,
            "position_id": position_id,
            "week_start": str(lot["week"].date()),
            "qty_per_night": qty,
            "price_multiplier": mult,
            "chosen": {k: chosen_row.get(k) for k in ("instrument", "release_days_before")},
            "options": rows,
            "assumptions": ASSUMPTIONS
            if self.source == "synthetic"
            else "uploaded supplier_terms; whole cost paid at signing (engine/upload.py)",
        }

    def _direct_terms(self, i: int) -> dict | None:
        """Direct-contract terms for lot i: hotels only. Synthetic world: ASSUMED
        (synth.DIRECT_CONTRACT, cost share x the lot's mean list price). Uploads: the uploaded
        supplier_terms row of type direct_contract, with the ASSUMED minimum take."""
        ctx = self.ctx()
        lot = ctx["lots"].table.iloc[i]
        if lot["product_type"] != "hotel":
            return None
        if self.source == "synthetic":
            cost = synth.DIRECT_CONTRACT["cost_share"] * float(np.mean(ctx["lots"].price[i]))
            return {**synth.DIRECT_CONTRACT, "unit_cost": cost}
        uploaded = ctx["terms_by_lot"].get(lot["lot_id"], {}).get("direct_contract")
        return None if uploaded is None else {**synth.DIRECT_CONTRACT, **uploaded}

    def direct_contract_candidates(self) -> dict:
        """Lots where a direct contract (volume commitment with a minimum take, no release;
        terms ASSUMED in ml/reports/synthetic_assumptions.md) beats the lot's current terms:
        the plan's contract if held, else free sale. For each hotel lot the direct contract is
        scored at the quantities the plan considers (0.25-1.25 x median nightly demand, and the
        held quantity) on the plan's scenarios; the best quantity is compared with the current
        terms. Sorted by the gain in expected profit; `break_even_unit_cost` is the direct unit
        cost at which the gain is zero (profit is linear in the unit cost)."""
        start = time.perf_counter()
        ctx = self.ctx()
        cands, profits = ctx["cands"], ctx["profits"]
        held = {int(cands.loc[j, "lot"]): j for j in self._held()}
        rows = []
        for i, lot in enumerate(ctx["lots"].table.itertuples()):
            direct = self._direct_terms(i)
            if direct is None:
                continue
            need = max(1.0, float(np.nanmean(ctx["lots"].p50[i])))
            qtys = {max(1, round(level * need)) for level in plan.QTY_LEVELS}
            if i in held:
                j = held[i]
                current, mult = profits[j], float(cands.loc[j, "multiplier"])
                qtys.add(int(cands.loc[j, "qty"]))
                instrument = cands.loc[j, "option"]
            else:
                current, mult, instrument = np.zeros(profits.shape[1]), 1.0, "free_sale"
            outs = {
                q: self._lot_profit(i, "direct_contract", q, mult, direct["unit_cost"], direct)
                for q in sorted(qtys)
            }
            scored = {q: out["profit"] for q, out in outs.items()}
            qty = max(scored, key=lambda q: scored[q].mean())
            gain = scored[qty].mean() - current.mean()
            paid = float(outs[qty]["held"].mean())  # units paid: profit falls by this per INR
            if gain <= 0:
                continue
            rows.append(
                {
                    "position_id": lot.lot_id,
                    "product_key": lot.product_key,
                    "destination": lot.destination,
                    "week_start": str(lot.week.date()),
                    "current_instrument": instrument,
                    "current_expected_profit": _money(current.mean()),
                    "current_cvar95_loss": _money(plan.cvar_loss(current)),
                    "direct_qty_per_night": int(qty),
                    "direct_unit_cost": _money(direct["unit_cost"]),
                    "min_take_units": int(np.ceil(direct["min_take_share"] * qty)) * 7,
                    "direct_capital": _money(
                        direct["unit_cost"] * qty * 7 * direct["pay_share_upfront"]
                    ),
                    **{f"direct_{k}": v for k, v in _summary(scored[qty]).items()},
                    "gain": _money(gain),
                    "break_even_unit_cost": _money(direct["unit_cost"] + gain / paid),
                }
            )
        rows.sort(key=lambda r: -r["gain"])
        return {
            "source": self.source,
            "synthetic": self.source == "synthetic",
            "candidates": rows,
            "lots_checked": int(
                sum(self._direct_terms(i) is not None for i in range(len(ctx["lots"].table)))
            ),
            "terms": {k: v for k, v in synth.DIRECT_CONTRACT.items() if k != "release_days_before"},
            "note": "Each row compares one lot on its own; the budget and the CVaR95 limit are not "
            "checked here. Gains follow from the assumed terms: "
            "the break-even unit cost is the direct unit cost at which the gain is zero.",
            "assumptions": ASSUMPTIONS
            if self.source == "synthetic"
            else "uploaded direct_contract supplier_terms; minimum take ASSUMED",
            "seconds": round(time.perf_counter() - start, 2),
        }

    # ----- 2b. evaluate a supplier offer -------------------------------------------------------
    def evaluate_offer(
        self,
        week_start: str,
        instrument: str,
        qty_per_night: int,
        unit_cost: float,
        product_key: str | None = None,
        destination: str | None = None,
        product_type: str | None = None,
        release_days_before: int | None = None,
        pay_share_upfront: float | None = None,
        price_multiplier: float = 1.0,
    ) -> dict:
        """Score a supplier's offer ("X units per night at cost C on terms T for week W: take
        it?") on the plan's demand scenarios for the lot it covers.

        The lot is found by `product_key`, or by `destination` + `product_type` when that names
        one product; `week_start` may be any date in the lot's week. Terms not given come from
        the lot's current terms for `instrument` (synthetic assumptions or uploaded
        supplier_terms). Returns the same profit fields as one `term_value` option
        (expected_profit, profit_p50, prob_loss, cvar95_loss; profit is over free sale at list
        price), `value_vs_free_sale`, `walk_away_unit_cost` (unit cost at which the offer is
        worth exactly as much as free sale; profit is linear in unit cost), `target_unit_cost`
        (unit cost at which the worst 5% of scenarios breaks even, CVaR95 loss = 0, as in
        `negotiation` at list price; measured against free sale scenario by scenario, so it is
        never above the walk-away cost; None if even a zero cost leaves a tail loss) and
        `plan_impact`:
        the plan's capital, expected profit and CVaR95 loss before and after taking the offer.
        If the plan already holds a contract on this lot the offer replaces it (one contract per
        lot, as in the optimiser).
        """
        return self._offer(
            week_start,
            instrument,
            qty_per_night,
            unit_cost,
            product_key,
            destination,
            product_type,
            release_days_before,
            pay_share_upfront,
            price_multiplier,
        )[0]

    def _offer(
        self,
        week_start,
        instrument,
        qty_per_night,
        unit_cost,
        product_key=None,
        destination=None,
        product_type=None,
        release_days_before=None,
        pay_share_upfront=None,
        price_multiplier=1.0,
    ) -> tuple[dict, dict | None]:
        """`evaluate_offer`'s result, plus (unless it is an error) the offer's scenario profits,
        lot index and capital for `evaluate_offers`."""
        ctx = self.ctx()
        table = ctx["lots"].table

        def error(message: str, **extra) -> tuple[dict, None]:
            return {"source": self.source, "error": message, **extra}, None

        if qty_per_night < 1 or unit_cost < 0 or price_multiplier <= 0:
            return error("qty_per_night must be >= 1, unit_cost >= 0, price_multiplier > 0")
        if pay_share_upfront is not None and not 0 <= pay_share_upfront <= 1:
            return error("pay_share_upfront must be between 0 and 1")
        if product_key is not None:
            match = table[table["product_key"] == product_key]
        else:
            match = table[
                (table["destination"] == destination) & (table["product_type"] == product_type)
            ]
        keys = sorted(match["product_key"].unique())
        if not keys:
            return error("no planned product matches", product_keys=[])
        if len(keys) > 1:
            return error("several products match; pass product_key", product_keys=keys)
        day = pd.Timestamp(week_start)
        week = match[(match["week"] <= day) & (match["week"] + pd.Timedelta(days=7) > day)]
        if week.empty:
            return error(
                "week is outside the planning window",
                weeks=[str(w.date()) for w in sorted(match["week"].unique())],
            )
        i = int(week.index[0])
        lot = table.iloc[i]
        product = lot["product_type"]
        if instrument not in plan.OPTIONS.get(product, []):
            return error(
                f"{instrument} is not modelled for {product}",
                instruments=plan.OPTIONS.get(product, []),
            )
        base = ctx["terms_by_lot"][lot["lot_id"]].get(instrument)
        if base is None and self.source == "synthetic":
            base = synth.params(SEED)["terms"][instrument]
        base = base or {"release_days_before": None, "refund_after_release": 0.0}
        terms = {
            **base,
            "unit_cost": float(unit_cost),
            "pay_share_upfront": float(
                base.get("pay_share_upfront", 1.0)
                if pay_share_upfront is None
                else pay_share_upfront
            ),
        }
        if release_days_before is not None:
            terms["release_days_before"] = int(release_days_before)
        days = terms["release_days_before"]
        release_by = None if days is None else lot["week"] - pd.Timedelta(days=days)
        if release_by is not None and release_by <= self.as_of:
            return error(f"release date {release_by.date()} has passed; the offer cannot be used")

        qty, mult = int(qty_per_night), float(price_multiplier)

        def profit_at(cost: float) -> np.ndarray:
            return self._lot_profit(i, instrument, qty, mult, cost, terms)["profit"]

        profit = profit_at(unit_cost)
        fs_profit = self._lot_profit(i, "free_sale", 0, mult, 0.0)["profit"]
        free_sale = fs_profit.mean()
        slope = profit_at(0.0).mean() - profit_at(1.0).mean()  # expected profit lost per INR
        walk_away = (profit_at(0.0).mean() - free_sale) / slope if slope > 0 else None
        target = None  # as in negotiation(): worst 5% breaks even
        if walk_away is not None and walk_away > 0:

            def tail_loss(cost: float) -> float:  # against free sale, scenario by scenario
                return plan.cvar_loss(profit_at(cost) - fs_profit)

            low, high = 0.0, walk_away
            if tail_loss(0.0) > 0:
                low = high = None
            for _ in range(40 if low is not None else 0):  # tail loss rises with unit cost
                mid = (low + high) / 2
                low, high = (mid, high) if tail_loss(mid) <= 0 else (low, mid)
            target = low
        capital = unit_cost * qty * 7 * terms["pay_share_upfront"]

        picks, cands, profits = self._held(), ctx["cands"], ctx["profits"]
        replaced = [j for j in picks if int(cands.loc[j, "lot"]) == i]
        n = profits.shape[1]
        before = profits[picks].sum(axis=0) if picks else np.zeros(n)
        after = before - (profits[replaced].sum(axis=0) if replaced else 0) + profit
        cap_before = float(cands.loc[picks, "capital"].sum()) if picks else 0.0
        cap_after = cap_before - float(cands.loc[replaced, "capital"].sum()) + capital
        b, a = _summary(before), _summary(after)
        result = {
            "source": self.source,
            "position_id": lot["lot_id"],
            "product_key": lot["product_key"],
            "destination": lot["destination"],
            "product": product,
            "week_start": str(lot["week"].date()),
            "instrument": instrument,
            "qty_per_night": qty,
            "units": qty * 7,
            "unit_cost": _money(unit_cost),
            "price_multiplier": mult,
            "release_days_before": days,
            "release_by": _date(release_by),
            "refund_after_release": terms["refund_after_release"],
            "pay_share_upfront": terms["pay_share_upfront"],
            "capital": _money(capital),
            **_summary(profit),
            "value_vs_free_sale": _money(profit.mean() - free_sale),
            "walk_away_unit_cost": None if walk_away is None else _money(max(walk_away, 0.0)),
            "target_unit_cost": None if target is None else _money(target),
            "verdict": "take" if profit.mean() - free_sale > 0 else "decline",
            "plan_impact": {
                "replaces": cands.loc[replaced[0], "option"] if replaced else None,
                "capital_before": _money(cap_before),
                "capital_after": _money(cap_after),
                "budget": _money(ctx["budget"]),
                "within_budget": bool(cap_after <= ctx["budget"] + 1e-6),
                "expected_profit_before": b["expected_profit"],
                "expected_profit_after": a["expected_profit"],
                "cvar95_loss_before": b["cvar95_loss"],
                "cvar95_loss_after": a["cvar95_loss"],
                "cvar95_change": _money(a["cvar95_loss"] - b["cvar95_loss"]),
                "risk_limit": _money(ctx["limit"]),
                "within_risk_limit": bool(a["cvar95_loss"] <= ctx["limit"] + 1e-6),
            },
            "scenarios": int(n),
            "assumptions": ASSUMPTIONS
            if self.source == "synthetic"
            else "uploaded supplier_terms; whole cost paid at signing (engine/upload.py)",
        }
        return result, {"profit": profit, "lot": i, "capital": capital}

    def evaluate_offers(self, offers: list[dict]) -> dict:
        """Score several supplier offers (each a dict of `evaluate_offer` arguments) and choose
        the subset that adds the most expected profit to the plan within the budget and the
        CVaR95 limit. At most one contract per lot: an offer replaces the plan's contract on its
        lot, and two offers on one lot exclude each other. Exhaustive search over subsets, so
        at most MAX_OFFERS offers.

        Returns `offers[]` (each `evaluate_offer` result with `index` and `chosen`), `chosen`
        (indexes), and the plan `before` and `after` taking the chosen offers: capital,
        expected_profit, profit_p50, prob_loss, cvar95_loss, with budget and risk_limit."""
        start = time.perf_counter()
        if not 1 <= len(offers) <= MAX_OFFERS:
            return {"source": self.source, "error": f"send 1 to {MAX_OFFERS} offers"}
        ctx = self.ctx()
        scored = [self._offer(**o) for o in offers]
        picks, cands, profits = self._held(), ctx["cands"], ctx["profits"]
        n = profits.shape[1]
        before = profits[picks].sum(axis=0) if picks else np.zeros(n)
        cap_before = float(cands.loc[picks, "capital"].sum()) if picks else 0.0
        held = {int(cands.loc[j, "lot"]): j for j in picks}
        usable = [k for k, (_, x) in enumerate(scored) if x is not None]
        best = ((), before, cap_before)
        # ponytail: 2^n subsets, fine for MAX_OFFERS; use plan.optimise for larger batches
        for size in range(1, len(usable) + 1):
            for subset in itertools.combinations(usable, size):
                lots = [scored[k][1]["lot"] for k in subset]
                if len(set(lots)) < len(lots):
                    continue
                gone = [held[i] for i in lots if i in held]
                total = before - (profits[gone].sum(axis=0) if gone else 0)
                total = total + sum(scored[k][1]["profit"] for k in subset)
                cap = (
                    cap_before
                    - float(cands.loc[gone, "capital"].sum())
                    + sum(scored[k][1]["capital"] for k in subset)
                )
                if cap > ctx["budget"] + 1e-6 or plan.cvar_loss(total) > ctx["limit"] + 1e-6:
                    continue
                if total.mean() > best[1].mean() + 1e-6:
                    best = (subset, total, cap)

        def state(profit, capital) -> dict:
            return {"capital": _money(capital), **_summary(profit)}

        return {
            "source": self.source,
            "offers": [
                {"index": k, "chosen": k in best[0], **result}
                for k, (result, _) in enumerate(scored)
            ],
            "chosen": list(best[0]),
            "before": state(before, cap_before),
            "after": state(best[1], best[2]),
            "budget": _money(ctx["budget"]),
            "risk_limit": _money(ctx["limit"]),
            "method": "every subset of the offers, at most one contract per lot, scored on the "
            "same demand scenarios; the subset with the highest expected profit within the "
            "budget and the CVaR95 limit",
            "seconds": round(time.perf_counter() - start, 2),
        }

    # ----- 2c. release advice ------------------------------------------------------------------
    def release_advice(self, position_id: str) -> dict:
        """How many units of a held releasable contract to hand back by its release date, given
        the bookings on the books now (the normal case; `stress` covers events).

        The plan's demand scenarios are re-weighted by how likely each one makes today's
        bookings: booked-to-date ~ Binomial(scenario weekly demand, share usually booked by
        now). Each smaller quantity the plan considered for this lot, and returning every unit, is
        scored on the weighted scenarios; the advice is the quantity with the highest weighted
        expected profit. Scoring includes the contract's own release rule at the release date
        (engine/plan.py lot_profit), so "hold" on a releasable contract means waiting keeps the
        option to return units later and is worth more than returning them now.
        `effective_scenarios` (1 / sum of squared weights) says how many scenarios still carry
        the answer: a low number means the bookings sit at the edge of the forecast."""
        from scipy.stats import binom

        ctx = self.ctx()
        i = self._lot_index(position_id)
        held = [j for j in self._held() if i is not None and int(ctx["cands"].loc[j, "lot"]) == i]
        if not held:
            return {"source": self.source, "position_id": position_id, "error": "no contract held"}
        cands, row = ctx["cands"], ctx["cands"].loc[held[0]]
        lot = ctx["lots"].table.iloc[i]
        week = pd.Timestamp(lot["week"])
        terms = ctx["terms_by_lot"][lot["lot_id"]].get(row["option"]) or {}
        days = terms.get("release_days_before")
        release_by = None if days is None else week - pd.Timedelta(days=days)
        share = self._booking_curve(lot["product_type"])((week - self.as_of).days)
        booked = _on_books(self._week_nights(lot["product_key"], week), self.as_of)
        weekly = ctx["scen"][:, i, :].sum(axis=1)
        logw = binom.logpmf(booked, np.round(weekly).astype(int), min(max(share, 1e-6), 1.0))
        base = {
            "source": self.source,
            "position_id": position_id,
            "instrument": row["option"],
            "week_start": str(week.date()),
            "booked_to_date": float(booked),
            "expected_to_date": {
                q: round(float(np.quantile(weekly, k)) * share, 1)
                for q, k in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9))
            },
            "release_by": _date(release_by),
            "days_to_release": None if release_by is None else int((release_by - self.as_of).days),
            "current_units": int(row["qty"]) * 7,
        }
        if not np.isfinite(logw).any():
            return {
                **base,
                "action": "hold",
                "reason": "Bookings to date are outside every demand scenario; no advice.",
            }
        w = np.exp(logw - logw.max())
        w /= w.sum()
        qtys = sorted(
            {int(q) for q in cands[(cands["lot"] == i) & (cands["option"] == row["option"])]["qty"]}
            | {0, int(row["qty"])}  # 0 = return every unit, sell on free sale
        )
        scored = {}
        for q in (q for q in qtys if q <= row["qty"]):
            profit = self._lot_profit(i, row["option"], q, row["multiplier"], row["unit_cost"])
            scored[q] = profit["profit"]
        keep = max(scored, key=lambda q: float(w @ scored[q]))
        hold, best = scored[int(row["qty"])], scored[keep]
        can_release = release_by is not None and release_by > self.as_of
        if keep < row["qty"] and can_release:
            action = "release"
            reason = (
                f"{booked:.0f} units booked against {base['expected_to_date']['p50']:.0f} usually "
                f"booked by now. Returning {(int(row['qty']) - keep) * 7} units by "
                f"{release_by.date()} raises expected profit from {w @ hold:,.0f} to "
                f"{w @ best:,.0f}."
            )
        else:
            action, keep, best = "hold", int(row["qty"]), hold
            reason = (
                "The contract cannot be released (no release date, or it has passed)."
                if not can_release
                else "Keeping every unit has the highest expected profit given bookings so far; "
                f"units can still be returned up to {release_by.date()}, so check again closer "
                "to that date."
            )
        out = {
            **base,
            "can_release": bool(can_release),
            "recommended_units": keep * 7,
            "release_units": (int(row["qty"]) - keep) * 7,
            "expected_profit_hold": _money(w @ hold),
            "expected_profit_recommended": _money(w @ best),
            "expected_profit_change": _money(w @ best - w @ hold),
            "prob_loss_hold": round(float(w @ (hold < 0)), 4),
            "prob_loss_recommended": round(float(w @ (best < 0)), 4),
            "effective_scenarios": round(float(1 / (w**2).sum()), 1),
            "action": action,
            "reason": reason,
            "method": "plan scenarios re-weighted by the binomial likelihood of bookings to "
            "date; quantities the plan considered for this lot, scored on the weighted scenarios",
        }
        note = self.monitor()["note"]
        return {**out, "note": note} if note else out

    # ----- 2d. live sensitivity ----------------------------------------------------------------
    def sensitivity(self, position_id: str | None = None, changes: dict | None = None) -> dict:
        """Re-score the held portfolio (or one held lot) when an input moves, one at a time.

        `changes` maps a parameter to a list of relative changes (0.05 = +5%):
          "unit_cost": every contract's unit cost,
          "free_sale_cost_share": the cost of free sale as a share of price (the baseline the
            profit is measured against moves with it),
          "release_days": every releasable contract's release days before travel.
        Default: each by -10% and +10%. Positions, quantities and prices stay as planned (this
        is not a re-optimisation; the static table in synthetic_assumptions.md re-plans).
        Rows match that table: expected profit, change against the baseline, CVaR95 loss and
        probability of a loss, on the plan's scenarios."""
        start = time.perf_counter()
        changes = changes or {k: [-0.1, 0.1] for k in SENSITIVITY_PARAMETERS}
        unknown = set(changes) - set(SENSITIVITY_PARAMETERS)
        if unknown:
            return {
                "source": self.source,
                "error": f"unknown parameters: {sorted(unknown)}",
                "parameters": list(SENSITIVITY_PARAMETERS),
            }
        ctx = self.ctx()
        cands = ctx["cands"]
        held = self._held()
        if position_id is not None:
            i = self._lot_index(position_id)
            held = [j for j in held if i is not None and int(cands.loc[j, "lot"]) == i]
            if not held:
                return {"source": self.source, "position_id": position_id, "error": "not held"}

        def total(cost=0.0, fs=0.0, days=0.0) -> np.ndarray:
            out = np.zeros(ctx["profits"].shape[1])
            for j in held:
                row = cands.loc[j]
                i = int(row["lot"])
                terms = dict(ctx["terms_by_lot"][row["lot_id"]].get(row["option"]) or {})
                if days and terms.get("release_days_before") is not None:
                    terms["release_days_before"] = max(
                        1, round(terms["release_days_before"] * (1 + days))
                    )
                out += self._lot_profit(
                    i,
                    row["option"],
                    row["qty"],
                    row["multiplier"],
                    row["unit_cost"] * (1 + cost),
                    terms or None,
                    fs_share=ctx["fs_share"] * (1 + fs),
                )["profit"]
            return out

        base = total()
        rows = [{"parameter": "baseline", "change": 0.0, **_summary(base)}]
        for name, values in changes.items():
            for c in values:
                arg = {"unit_cost": "cost", "free_sale_cost_share": "fs", "release_days": "days"}
                profit = total(**{arg[name]: float(c)})
                rows.append({"parameter": name, "change": float(c), **_summary(profit)})
        for r in rows:
            r["change_vs_baseline"] = (
                round(r["expected_profit"] / rows[0]["expected_profit"] - 1, 4)
                if rows[0]["expected_profit"]
                else None
            )
            r["label"] = (
                "baseline"
                if r["parameter"] == "baseline"
                else f"{SENSITIVITY_PARAMETERS[r['parameter']]} {r['change']:+.0%}"
            )
        return {
            "source": self.source,
            "synthetic": self.source == "synthetic",
            "position_id": position_id,
            "positions": len(held),
            "rows": rows,
            "method": "held positions re-scored on the plan's demand scenarios with one input "
            "changed at a time; quantities and prices fixed (no re-optimisation)",
            "seconds": round(time.perf_counter() - start, 2),
        }

    # ----- 2e. track record --------------------------------------------------------------------
    def track_record(self) -> dict:
        """Forecasts and profits against what happened, from ml/reports/track_record.json
        (engine/track_record.py): per destination and per week ahead, p10-p90 coverage, bias and
        WAPE of the planner's band against the demand path that occurred (SYNTHETIC worlds 0-2,
        both backtest planning dates), with `on_target` (coverage 75-85% and |bias| <= 10%);
        and planned against realised profit per plan, SYNTHETIC and REAL DATA (Portugal
        hotels, contract terms ASSUMED). Each section carries its own label."""
        path = REPORTS / "track_record.json"
        if not path.exists():
            return {"source": "reports", "error": "run `uv run python -m engine.track_record`"}
        return {"source": "reports", **json.loads(path.read_text())}

    # ----- 2f. why this forecast -----------------------------------------------------------------
    def _explainer(self):
        """The planner's p50 demand model and forecast panel for the current data (cached;
        concurrent first callers wait for one fit)."""
        ctx = self.ctx()
        with _BUILD:
            if self._explain is None or self._explain[0] is not ctx:
                self._explain = (ctx, *self._fit_explainer(ctx))
        return self._explain[1], self._explain[2]

    def _fit_explainer(self, ctx):
        import lightgbm as lgb

        from ml.tasks import demand

        if self.source == "synthetic":
            train, test = plan.demand_panels(SEED, ORIGIN)
        else:
            train, test = ctx["panels"]
        model = lgb.LGBMRegressor(
            objective="quantile", alpha=0.5, random_state=0, verbose=-1, **plan.LGB_PARAMS
        )
        model.fit(train[demand.FEATURES], train["y"])
        return model, test

    def explain(self, position_id: str) -> dict:
        """Why the demand forecast for a lot is what it is: the planner's p50 model (LightGBM,
        the chosen demand model) broken into feature contributions (SHAP values, LightGBM
        `pred_contrib`) for the lot's 7 nights, grouped into plain drivers: season and day of
        week, public holidays, last year's level and the last 4 weeks, bookings already on
        the books, and the market's usual size. Contributions are against an average week
        of the training data and add up to the model's forecast for the week.

        The model forecasts the market series (synthetic: requests for one product type,
        destination and origin airport; uploads: net units of the product); the lot's own
        forecast is its share of the series, net of cancellations, then calibrated, so
        `lot_demand_p50` is given beside it."""
        from ml.tasks import demand

        start = time.perf_counter()
        ctx = self.ctx()
        i = self._lot_index(position_id)
        if i is None:
            return {"source": self.source, "position_id": position_id, "error": "unknown lot"}
        lot = ctx["lots"].table.iloc[i]
        if self.source == "synthetic":
            product = _products().loc[lot["product_key"]]
            series = f"{product['product_type']}|{product['destination']}|"
            series += "" if pd.isna(product["origin"]) else str(product["origin"])
            unit = "requests"
        else:
            series, unit = lot["product_key"], "net units"
        model, test = self._explainer()
        week = pd.Timestamp(lot["week"])
        rows = test[
            (test["series"].astype(str) == series)
            & (test["night"] >= week)
            & (test["night"] < week + pd.Timedelta(days=7))
        ]
        if rows.empty:
            return {"source": self.source, "position_id": position_id, "error": "no forecast rows"}
        contrib = model.predict(rows[demand.FEATURES], pred_contrib=True).sum(axis=0)
        by_feature = dict(zip(demand.FEATURES, contrib[:-1], strict=True))
        base = float(contrib[-1])
        drivers = []
        for name, (label, features) in EXPLAIN_GROUPS.items():
            effect = float(sum(by_feature[f] for f in features))
            share = effect / base if base else None
            drivers.append(
                {
                    "driver": name,
                    "label": label,
                    "effect": round(effect, 1),
                    "effect_share_of_average": None if share is None else round(share, 4),
                    "direction": "up" if effect > 0 else "down" if effect < 0 else "none",
                    "features": {f: round(float(by_feature[f]), 1) for f in features},
                }
            )
        drivers.sort(key=lambda d: -abs(d["effect"]))
        forecast = base + sum(d["effect"] for d in drivers)
        text = [
            f"{d['label']}: {d['effect']:+,.0f} {unit} for the week "
            f"({d['effect_share_of_average']:+.0%} against an average week)."
            for d in drivers
            if base and abs(d["effect"]) >= 0.01 * base
        ]
        return {
            "source": self.source,
            "position_id": position_id,
            "product_key": lot["product_key"],
            "series": series,
            "week_start": str(week.date()),
            "unit": unit,
            "average_week": round(base, 1),
            "series_forecast_p50": round(forecast, 1),
            "lot_demand_p50": round(float(np.nansum(ctx["lots"].p50[i])), 1),
            "drivers": drivers,
            "text": text,
            "method": "SHAP contributions (LightGBM pred_contrib) of the planner's p50 demand "
            "model, summed over the lot's 7 nights and grouped by driver",
            "seconds": round(time.perf_counter() - start, 2),
        }

    # ----- 2g. event library --------------------------------------------------------------------
    def risk_events(self) -> dict:
        """Past disruptions and festivals known at the as-of date, with the measured demand
        change (requests per day during the event against the 28 days either side), as presets
        for `stress` (`demand_shock` = the measured ratio; festivals give ratios above 1).
        Per destination: the weekly chance of a disruption and the median measured drop, as
        the planner uses them (plan.disruption_risk). SYNTHETIC events only: uploads carry no
        event table, so the list is empty with a note."""
        if self.source != "synthetic":
            return {
                "source": self.source,
                "events": [],
                "destinations": [],
                "note": "No event table in the uploaded data; type the event in the stress "
                "test instead.",
            }
        past = plan.event_impacts(SEED, self.as_of, ("disruption", "festival"))
        past = past[past["announced_at"].dt.tz_localize(None) <= self.as_of]
        events = [
            {
                "event_id": e.event_id,
                "kind": e.kind,
                "name": e.name,
                "destination": e.destination,
                "starts_on": _date(e.starts_on),
                "ends_on": _date(e.ends_on),
                "days": int((e.ends_on - e.starts_on).days) + 1,
                "demand_ratio": round(float(e.demand_ratio), 3),
                "demand_change": round(float(e.demand_ratio) - 1, 3),
                "preset": {
                    "destination": e.destination,
                    "demand_shock": round(float(e.demand_ratio), 2),
                    "days": int((e.ends_on - e.starts_on).days) + 1,
                    "kind": e.kind,
                },
            }
            for e in past.sort_values("starts_on", ascending=False).itertuples()
        ]
        risk = self.ctx()["risk"]
        destinations = []
        for d, p in sorted(risk["weekly_probability"].items()):
            drops = [
                e["demand_ratio"]
                for e in events
                if e["destination"] == d and e["kind"] == "disruption"
            ]
            destinations.append(
                {
                    "destination": d,
                    "weekly_probability": round(p, 4),
                    "past_disruptions": len(drops),
                    "median_demand_ratio": round(float(np.median(drops)), 3) if drops else None,
                }
            )
        return {
            "source": self.source,
            "synthetic": True,
            "as_of": str(self.as_of.date()),
            "events": events,
            "destinations": destinations,
            "method": "demand ratio: requests per day during the event over the 28 days either "
            "side; weekly probability: disrupted days per destination-year before the as-of "
            "date, as the planner uses it",
        }

    # ----- 2h. air fare outlook --------------------------------------------------------------
    def fare_outlook(self, route: str) -> dict:
        """Market fare 7 days ahead for each flight on `route` (e.g. "DFW-ORD"), from the chosen
        fares model (lightgbm_cqr, ml/reports/fares_us.md) on the US airfares data: REAL DATA,
        public, research and education use only, not TBO data, fares in USD. Per departure:
        today's cheapest fare and the p10/p50/p90 fare 7 search days later, with a hint; and
        an overall hint for an air series on the route: when market fares are expected to rise,
        seats locked now are worth more (buy now); when they are expected to fall, waiting a
        week is cheaper. Threshold: a median move of FARE_MOVE either way."""
        from ml.data import aviation
        from ml.tasks import fares

        start = time.perf_counter()
        if not aviation.US_FARES.exists():
            return {
                "source": "real data",
                "error": "The US fares data is not on this server: its licence (research and "
                "education use only) does not allow redistributing it with a public deployment.",
                "routes": [],
            }
        model = fares.outlook_model("us")
        routes = sorted(model["latest"]["route"].astype(str).unique())
        if route not in routes:
            return {"source": "real data", "error": "unknown route", "routes": routes}
        frame = fares.outlook(route)

        def hint(fare, p10, p50, p90) -> str:
            if p10 > fare:
                return "buy now: even the low end is above today's fare"
            if p90 < fare:
                return "wait: even the high end is below today's fare"
            if p50 > fare * (1 + FARE_MOVE):
                return "likely to rise"
            if p50 < fare * (1 - FARE_MOVE):
                return "likely to fall"
            return "no clear move"

        departures = [
            {
                "departure_date": _date(r.departure_date),
                "days_before": int(r.days_before),
                "fare": _money(r.fare),
                "p10": _money(r.p10),
                "p50": _money(r.p50),
                "p90": _money(r.p90),
                "change_p50": round(float(r.p50 / r.fare - 1), 4),
                "hint": hint(r.fare, r.p10, r.p50, r.p90),
            }
            for r in frame.itertuples()
        ]
        median = float(np.median([d["change_p50"] for d in departures]))
        if median > FARE_MOVE:
            overall = (
                "Fares on this route are expected to rise over the next week: locking series "
                "seats now is favoured."
            )
        elif median < -FARE_MOVE:
            overall = (
                "Fares on this route are expected to fall over the next week: waiting is favoured."
            )
        else:
            overall = "No clear fare move expected over the next week."
        return {
            "source": "real data",
            "data": "US airfares 2026 (public; research and education use only; not TBO data)",
            "currency": "USD",
            "route": route,
            "as_of": _date(model["as_of"]),
            "horizon_days": fares.STEP,
            "median_change_p50": round(median, 4),
            "share_rising": round(float(np.mean([d["change_p50"] > 0 for d in departures])), 4),
            "hint": overall,
            "departures": departures,
            "model": "lightgbm_cqr, the model chosen in ml/reports/fares_us.md (p10-p90 coverage "
            "75.8% out of sample), refitted on every row with a known 7-day-later fare",
            "seconds": round(time.perf_counter() - start, 2),
        }

    # ----- 3. negotiation brief ----------------------------------------------------------------
    def negotiation(self, position_id: str) -> dict:
        """Negotiation brief for one lot, plain text fields only.

        walk_away_price: unit cost at which expected profit over free sale reaches zero (free
        sale is the alternative if there is no deal). target_price: unit cost at which even the
        worst 5% of scenarios break even (CVaR95 loss = 0). The ask lists better terms ranked by
        their value from `term_value`, then the largest worthwhile block size.
        """
        ctx = self.ctx()
        i = self._lot_index(position_id)
        if i is None:
            return {"source": self.source, "position_id": position_id, "error": "unknown lot"}
        values = self.term_value(position_id)
        lot = ctx["lots"].table.iloc[i]
        option = values["chosen"]["instrument"]
        contracts = ctx["terms_by_lot"][lot["lot_id"]]
        if option in (None, "free_sale"):
            if not contracts:
                return {
                    "source": self.source,
                    "position_id": position_id,
                    "summary": "No contract is available for this lot; stay on free sale.",
                }
            option = next(iter(contracts))
        terms = dict(contracts[option])
        qty, mult = values["qty_per_night"], values["price_multiplier"]

        fs_profit = self._lot_profit(i, "free_sale", 0, mult, 0.0)["profit"]

        def profit_at(cost: float) -> np.ndarray:  # against free sale at the same price
            return self._lot_profit(i, option, qty, mult, cost, terms)["profit"] - fs_profit

        p0, p1 = profit_at(0.0).mean(), profit_at(1.0).mean()
        slope = p0 - p1
        walk_away = p0 / slope if slope > 0 and p0 > 0 else None
        target = None
        if walk_away is not None:
            low, high = 0.0, walk_away
            for _ in range(40):  # CVaR95 loss rises with the unit cost
                mid = (low + high) / 2
                low, high = (mid, high) if plan.cvar_loss(profit_at(mid)) <= 0 else (low, mid)
            target = low
        current = terms["unit_cost"]
        better = [
            r
            for r in values["options"]
            if r.get("modelled") and r["instrument"] == option and r["value_vs_chosen"] > 0
        ]
        asks = [
            {
                "ask": f"Release date {r['release_days_before']} days before travel "
                f"({r['release_by']}) instead of {terms['release_days_before']} days",
                "value": r["value_vs_chosen"],
                "evidence": f"Expected profit {r['expected_profit']:,.0f} against "
                f"{r['expected_profit'] - r['value_vs_chosen']:,.0f} on current terms at the "
                "same quantity and price, over 200 scenarios.",
            }
            for r in sorted(better, key=lambda r: -r["value_vs_chosen"])
        ]
        max_qty = _max_quantity(self, i, option, mult, current, terms, qty)
        asks.append(
            {
                "ask": f"Block size up to {max_qty} units per night (plan: {qty})",
                "value": None,
                "evidence": "Largest quantity whose expected profit over free sale is still "
                f"positive at the current unit cost {current:,.0f}.",
            }
        )
        chosen_profit = profit_at(current)
        risks = [
            (
                "Chance of losing money on this lot at current terms: "
                f"{(chosen_profit < 0).mean():.0%} of scenarios."
            ),
            (
                f"Average result in the worst 5% of scenarios: {-plan.cvar_loss(chosen_profit):,.0f} "
                "(negative means a loss)."
            ),
        ]
        weekly = ctx.get("risk", {}).get("weekly_probability", {}).get(lot["destination"])
        if weekly is not None:
            risks.append(
                f"Estimated weekly chance of a disruption in {lot['destination']}, from past "
                f"events: {weekly:.0%}."
            )
        if self.source == "synthetic":
            risks.append("Terms and prices here are planning assumptions, not TBO data.")
        return {
            "source": self.source,
            "position_id": position_id,
            "instrument": option,
            "current_price": _money(current),
            "target_price": None if target is None else _money(target),
            "walk_away_price": None if walk_away is None else _money(walk_away),
            "evidence": {
                "target_price": "Unit cost at which the average of the worst 5% of 200 demand "
                "scenarios breaks even against free sale, at the planned quantity and price.",
                "walk_away_price": "Unit cost at which expected profit over free sale is zero; "
                "above it free sale is better.",
            },
            "ask": asks,
            "risks": risks,
            "assumptions": values["assumptions"],
        }

    # ----- 4. pricing --------------------------------------------------------------------------
    def pricing(self, position_id: str) -> dict:
        """Price grid for one lot from the chosen elasticity model (log-log regression with
        calendar controls, ml/reports/elasticity_synthetic.md): expected units sold, expected
        profit over free sale and its p10/p90 at each price, the elasticity estimate with its
        95% interval, and the recommended price (highest expected profit). Elasticity has only
        been validated on SYNTHETIC data."""
        ctx = self.ctx()
        i = self._lot_index(position_id)
        if i is None:
            return {"source": self.source, "position_id": position_id, "error": "unknown lot"}
        lot = ctx["lots"].table.iloc[i]
        estimate = _elasticity_with_interval(self, lot["product_key"])
        if estimate is None:
            return {
                "source": self.source,
                "position_id": position_id,
                "synthetic": self.source == "synthetic",
                "error": "no elasticity estimate for this product (needs price variation and "
                "at least 60 open nights)",
            }
        if estimate["ci95"][1] >= 0:
            return {
                "source": self.source,
                "position_id": position_id,
                "synthetic": self.source == "synthetic",
                "elasticity": estimate,
                "error": f"elasticity estimate {estimate['estimate']:+.2f} (95% interval "
                f"{estimate['ci95'][0]:+.2f} to {estimate['ci95'][1]:+.2f}) is not reliably "
                "negative: in this data rates rise with demand and the regression cannot separate "
                "the price effect, so no price advice is given",
            }
        held = [j for j in self._held() if int(ctx["cands"].loc[j, "lot"]) == i]
        if held:
            row = ctx["cands"].loc[held[0]]
            option, qty, cost = row["option"], int(row["qty"]), float(row["unit_cost"])
        else:
            option, qty, cost = "free_sale", 0, 0.0
        base_price = float(np.mean(ctx["lots"].price[i]))
        grid = []
        for m in PRICE_GRID:
            out = self._lot_profit(i, option, qty, m, cost, elasticity=estimate["estimate"])
            sold = out["demand"] - out["missed"]
            grid.append(
                {
                    "price_multiplier": m,
                    "price": _money(base_price * m),
                    "expected_units": round(float(sold.mean()), 1),
                    "expected_profit": _money(out["profit"].mean()),
                    "profit_p10": _money(np.quantile(out["profit"], 0.1)),
                    "profit_p90": _money(np.quantile(out["profit"], 0.9)),
                }
            )
        return {
            "source": self.source,
            "position_id": position_id,
            "synthetic": self.source == "synthetic",
            "instrument": option,
            "qty_per_night": qty,
            "list_price": _money(base_price),
            "elasticity": estimate,
            "recommended": max(grid, key=lambda g: g["expected_profit"]),
            "grid": grid,
            "caution": "Elasticity has only been validated on the modelled market "
            "(ml/reports/elasticity_synthetic.md). Profit is over free sale on the plan's "
            "scenarios.",
        }

    # ----- 5. position monitor -----------------------------------------------------------------
    def monitor(self) -> dict:
        """Per held position at the as-of date: units booked to date, expected pickup to date
        (p10/p50/p90 = weekly demand quantiles x the share usually booked by then), status
        against that band ("behind" below p10, "ahead" above p90, else "on_track"), days to the
        release date and whether a release decision is due within RELEASE_DUE_DAYS."""
        rows = []
        for _, row in self.plan[self.plan["option"] != "free_sale"].iterrows():
            week = pd.Timestamp(row["week"])
            share = self._booking_curve(row["product_type"])((week - self.as_of).days)
            band = {q: round(float(row[f"demand_{q}"]) * share, 1) for q in ("p10", "p50", "p90")}
            booked = float(_on_books(self._week_nights(row["product_key"], week), self.as_of))
            if booked < band["p10"]:
                status = "behind"
            elif booked > band["p90"]:
                status = "ahead"
            else:
                status = "on_track"
            terms = self._terms(row["lot_id"], row["option"])
            days = None if terms is None else terms["release_days_before"]
            release_by = None if days is None else week - pd.Timedelta(days=days)
            to_release = None if release_by is None else int((release_by - self.as_of).days)
            rows.append(
                {
                    "id": row["lot_id"],
                    "destination": row["destination"],
                    "week_start": str(week.date()),
                    "instrument": row["option"],
                    "units": int(row["qty_per_night"]) * 7,
                    "booked_to_date": booked,
                    "expected_to_date": band,
                    "status": status,
                    "release_by": _date(release_by),
                    "days_to_release": to_release,
                    "release_decision_due": to_release is not None
                    and 0 <= to_release <= RELEASE_DUE_DAYS,
                }
            )
        counts = pd.Series([r["status"] for r in rows], dtype=object).value_counts().to_dict()
        note = None
        nights = self._all_nights()
        if rows and not (nights["night"] >= min(pd.Timestamp(r["week_start"]) for r in rows)).any():
            note = (
                "No booking in the data is for any planned week (latest night booked: "
                f"{nights['night'].max().date()}), so every position reads 'behind': nothing is "
                "on the books yet, which says nothing about demand. Upload bookings made up to "
                "the as-of date for future travel to track pace."
            )
        return {
            "source": self.source,
            "as_of": str(self.as_of.date()),
            "note": note,
            "positions": rows,
            "counts": {k: int(counts.get(k, 0)) for k in ("behind", "on_track", "ahead")},
            "release_decisions_due": int(sum(r["release_decision_due"] for r in rows)),
        }

    # ----- 6. data hub -------------------------------------------------------------------------
    def ingest(self, path: str, kind: str, dataset_id: str | None = None) -> dict:
        """Validate an uploaded CSV or Parquet file against the canonical table `kind`
        (contracts/schema.md) and store it under data/processed/uploads/<dataset_id>/.

        Rejects files over 50 MB, other file types and unknown columns. Files are only parsed
        as data (pandas CSV and Parquet readers); nothing in an upload is executed. Returns row
        counts, errors with row numbers (1 = first data row), coverage dates and the readiness
        verdict. A dataset collects several tables under one `dataset_id`.
        """
        file = Path(path)
        fail = {"source": "uploaded", "accepted": False, "kind": kind, "file": file.name}
        if kind not in canonical.tables():
            return {**fail, "errors": [f"unknown kind {kind!r}"]}
        if not file.is_file():
            return {**fail, "errors": ["file not found"]}
        if file.stat().st_size > MAX_UPLOAD_BYTES:
            return {**fail, "errors": ["file is larger than 50 MB"]}
        suffix = file.suffix.lower()
        if suffix not in (".csv", ".parquet"):
            return {**fail, "errors": ["only .csv and .parquet files are accepted"]}
        try:
            frame = pd.read_csv(file) if suffix == ".csv" else pd.read_parquet(file)
        except Exception as exc:  # noqa: BLE001 - any parse failure is reported, not raised
            return {**fail, "errors": [f"could not read the file: {type(exc).__name__}"]}
        unknown = sorted(set(frame.columns) - {f.name for f in canonical.tables()[kind]})
        if unknown:
            return {
                **fail,
                "rows": len(frame),
                "errors": [f"unknown columns: {', '.join(unknown)}"],
            }
        report = canonical.readiness(kind, frame)
        accepted = report["verdict"] == "ready"
        dataset_id = dataset_id or _fingerprint(file)
        out = {
            "source": "uploaded",
            "accepted": accepted,
            "dataset_id": dataset_id if accepted else None,
            "kind": kind,
            "file": file.name,
            "rows": len(frame),
            "verdict": report["verdict"],
            "reasons": report["reasons"],
            "errors": report["errors"],
            "row_errors": _row_errors(kind, frame)[:200],
            "missing_optional": report["missing_optional"],
            "coverage": _coverage(kind, frame) if accepted else None,
        }
        if accepted:
            folder = UPLOADS / dataset_id
            folder.mkdir(parents=True, exist_ok=True)
            canonical.validate(kind, frame).to_parquet(folder / f"{kind}.parquet", index=False)
            meta_path = folder / "meta.json"
            meta = (
                json.loads(meta_path.read_text())
                if meta_path.exists()
                else {"dataset_id": dataset_id, "tables": {}}
            )
            meta["tables"][kind] = {
                "file": file.name,
                "rows": len(frame),
                "coverage": out["coverage"],
            }
            meta_path.write_text(json.dumps(meta, indent=2, default=str) + "\n")
        return out

    def datasets(self) -> list[dict]:
        """Uploaded datasets with their tables, rows and coverage dates."""
        if not UPLOADS.exists():
            return []
        return [
            {
                "source": "uploaded",
                **json.loads((d / "meta.json").read_text()),
                "active": d.name == self.dataset_id,
            }
            for d in sorted(UPLOADS.iterdir())
            if (d / "meta.json").exists()
        ]

    def rebuild(self, dataset_id: str) -> dict:
        """Forecast and plan on an uploaded dataset and switch the engine to it ("source":
        "uploaded"). Needs a `bookings` table; `supplier_terms` and `inventory_snapshots` are
        used when present. Without supplier terms nothing is bought and the verdict is
        "cannot recommend"."""
        start = time.perf_counter()  # includes loading the forecasting libraries
        from engine import upload

        folder = UPLOADS / dataset_id
        if not (folder / "bookings.parquet").exists():
            return {
                "source": "uploaded",
                "dataset_id": dataset_id,
                "switched": False,
                "verdict": "cannot recommend",
                "reasons": ["no bookings table uploaded"],
            }
        tables = {
            name: pd.read_parquet(folder / f"{name}.parquet")
            for name in ("bookings", "supplier_terms", "inventory_snapshots")
            if (folder / f"{name}.parquet").exists()
        }
        built = upload.build(
            tables["bookings"], tables.get("supplier_terms"), tables.get("inventory_snapshots")
        )
        kinds = tables["bookings"][["product_key", "product_type"]].drop_duplicates()
        built["bookings"] = tables["bookings"]
        built["nights"] = built["nights"].merge(
            kinds.rename(columns={"product_key": "series"}), on="series", how="left"
        )
        self._ctx = built
        self.source, self.as_of, self.dataset_id = "uploaded", built["as_of"], dataset_id
        self.plan = backtest.plan_table({**built, "picks": {"milp_cvar": built["picks"]}})
        return {
            "source": "uploaded",
            "dataset_id": dataset_id,
            "switched": True,
            "as_of": str(self.as_of.date()),
            "verdict": built["verdict"],
            "reasons": built["reasons"],
            "lots": len(built["lots"].table),
            "positions": int((self.plan["option"] != "free_sale").sum()),
            "seconds": round(time.perf_counter() - start, 1),
        }


# ----- helpers -----------------------------------------------------------------------------------
def _lines(picked: pd.DataFrame) -> list[dict]:
    return [
        {
            "position_id": r["lot_id"],
            "instrument": r["option"],
            "units": int(r["qty"]) * 7,
            "price_multiplier": float(r["multiplier"]),
            "capital": _money(r["capital"]),
            "incremental_profit": _money(r["expected_profit"]),
        }
        for _, r in picked.iterrows()
    ]


def _solve(cands, profits, budget, limit, time_limit):
    """Optimise over candidates that can add expected profit, mapping picks back."""
    keep = np.flatnonzero(cands["expected_profit"].to_numpy() > 0)
    if keep.size == 0:
        return [], {"status": "no candidate adds expected profit", "cut_short": False}
    sub = cands.iloc[keep].reset_index(drop=True)
    sub["lot"] = pd.factorize(sub["lot"])[0]
    picks, info = plan.optimise(
        sub, profits[keep], budget, limit, time_limit=time_limit, return_info=True
    )
    return [int(cands.index[keep[j]]) for j in picks], info


def _max_quantity(engine, i, option, mult, cost, terms, start) -> int:
    """Largest quantity per night with positive expected profit: coarse grid, then bisection."""

    free_sale = engine._lot_profit(i, "free_sale", 0, mult, 0.0)["profit"].mean()

    def positive(qty: int) -> bool:  # against free sale at the same price
        return engine._lot_profit(i, option, qty, mult, cost, terms)["profit"].mean() > free_sale

    upper = max(3 * start, 10)
    grid = sorted({max(1, round(upper * k / 20)) for k in range(1, 21)})
    good = [q for q in grid if positive(q)]
    if not good:
        return 0
    low = max(good)
    above = [q for q in grid if q > low]
    if not above:
        return low
    high = above[0]
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (mid, high) if positive(mid) else (low, mid)
    return low


def _on_books(nights: pd.DataFrame, when: pd.Timestamp) -> int:
    live = (nights["booking_date"] < when) & (
        nights["cancel_date"].isna() | (nights["cancel_date"] >= when)
    )
    return int(live.sum())


def _elasticity_with_interval(engine, product_key: str) -> dict | None:
    """The validated estimator (ml/tasks/elasticity.py, `loglog_controls`): log quantity on log
    price with month, weekday, holiday and trend controls, nights before the as-of date; 95%
    interval from the OLS standard error. Needs at least MIN_PRICE_NIGHTS nights and price
    variation, else None.

    Synthetic world: requests per night (including refused ones), as validated. Uploads: units
    sold per night against the average rate paid, sold-out nights dropped (sales there are
    capped); no holiday calendar. That version is NOT validated: sales understate demand and
    rates follow demand, so the estimate can be biased toward zero or even positive."""
    from ml.tasks import elasticity

    if engine.source == "synthetic":
        frame = elasticity.panel(SEED)
        frame = frame[(frame["product_key"] == product_key) & (frame["travel_date"] < ORIGIN)]
        method = (
            "log-log regression of requests on price with month, weekday, holiday and trend "
            "controls (the estimator chosen in ml/reports/elasticity_synthetic.md)"
        )
    else:
        from engine import upload

        frame = upload.night_prices(engine.ctx()["bookings"], engine.as_of)
        frame = frame[frame["product_key"] == product_key]
        method = (
            "log-log regression of units sold on the average rate paid per night with month, "
            "weekday and trend controls, sold-out nights dropped (uploaded data; not validated)"
        )
    if len(frame) < MIN_PRICE_NIGHTS or frame["log_p"].std() < 0.01:
        return None
    x = np.column_stack([frame["log_p"], elasticity.controls(frame)])
    y = frame["log_q"].to_numpy()
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ beta
    cov = (resid @ resid / max(len(y) - x.shape[1], 1)) * np.linalg.pinv(x.T @ x)
    se = float(np.sqrt(cov[0, 0]))
    return {
        "estimate": round(float(beta[0]), 3),
        "ci95": [round(float(beta[0] - 1.96 * se), 3), round(float(beta[0] + 1.96 * se), 3)],
        "method": method,
        "nights": len(frame),
    }


def _row_errors(kind: str, frame: pd.DataFrame) -> list[dict]:
    """Validation failures with row numbers (1 = first data row)."""
    import pandera.errors

    known = [c for c in frame.columns if c in {f.name for f in canonical.tables()[kind]}]
    try:
        canonical.schema(kind).validate(frame[known], lazy=True)
    except pandera.errors.SchemaErrors as exc:
        return [
            {
                "row": None if pd.isna(r["index"]) else int(r["index"]) + 1,
                "column": r["column"],
                "check": str(r["check"]),
                "value": None if pd.isna(r["failure_case"]) else str(r["failure_case"]),
            }
            for _, r in exc.failure_cases.iterrows()
        ]
    return []


def _coverage(kind: str, frame: pd.DataFrame) -> dict:
    known_at = canonical.known_at(kind)
    out = {}
    for column in (known_at, "travel_date", "starts_on", "valid_from"):
        if column in frame:
            values = pd.to_datetime(frame[column], errors="coerce", utc=column == known_at)
            out[column] = [_date(values.min()), _date(values.max())]
    return out


def _fingerprint(file: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with file.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()[:12]


def _note_for(task: str, dataset: str) -> str:
    for name in (f"{task}_{dataset}", f"{task}_dgca"):
        path = REPORTS / f"{name}.md"
        if path.exists():
            return path.read_text()
    return ""


def _section(text: str, label: str) -> str:
    import re

    match = re.search(rf"\*\*{label}\.\*\*(.*?)(?=\n\*\*[A-Z]|\Z)", text, re.DOTALL)
    return match.group(1).strip() if match else ""


_BUILD = threading.RLock()  # one build of the large cached inputs at a time (memory)


def _once(fn):
    """`functools.cache` that also makes concurrent first callers wait for one computation:
    on a 1 GB host, parallel builds of the planning inputs ran out of memory."""
    cached = cache(fn)

    @wraps(fn)
    def wrapper(*args):
        with _BUILD:
            return cached(*args)

    wrapper.cache_clear = cached.cache_clear
    return wrapper


@_once
def _planning_inputs() -> dict:
    """Synthetic planning inputs (lots, scenarios, candidates); cached for warm calls."""
    return backtest.plan_inputs(SEED, ORIGIN)


@_once
def _nights() -> pd.DataFrame:
    b = synth.load(SEED, "bookings")
    return pd.DataFrame(
        {
            "series": b["product_key"],
            "product_type": b["product_type"],
            "night": b["travel_date"],
            "booking_date": b["booked_at"].dt.tz_localize(None),
            "cancel_date": b["cancelled_at"].dt.tz_localize(None),
        }
    )


@_once
def _products() -> pd.DataFrame:
    return synth.load(SEED, "products").set_index("product_key")


@_once
def _leads(product_type: str) -> np.ndarray:
    """Lead days of finished, kept bookings before the as-of date, from the bookings already in
    memory (`_nights`); plan.release_share reads the bookings file on every call."""
    n = _nights()
    past = n[(n["night"] < ORIGIN) & n["cancel_date"].isna() & (n["product_type"] == product_type)]
    return (past["night"] - past["booking_date"]).dt.days.to_numpy()


@cache
def _release_share(product_type: str, days: int) -> float:
    """Same value as plan.release_share(SEED, ORIGIN, product_type, days) (tested)."""
    return float((_leads(product_type) > days).mean())


def _synthetic_context(plan_table: pd.DataFrame) -> dict:
    p = _planning_inputs()
    world = synth.params(SEED)
    costs = plan.unit_costs(SEED, p["lots"])
    terms_by_lot = {
        lot.lot_id: {
            option: {**world["terms"][option], "unit_cost": costs[(lot.lot_id, option)]}
            for option in plan.OPTIONS[lot.product_type]
            if (lot.lot_id, option) in costs
        }
        for lot in p["lots"].table.itertuples()
    }
    bought = plan_table[plan_table["option"] != "free_sale"][
        ["lot_id", "option", "qty_per_night", "multiplier"]
    ].rename(columns={"qty_per_night": "qty"})
    merged = p["cands"].reset_index().merge(bought, on=["lot_id", "option", "qty", "multiplier"])
    return {
        **p,
        "source": "synthetic",
        "as_of": ORIGIN,
        "picks": merged["index"].astype(int).tolist(),
        "terms_by_lot": terms_by_lot,
        "fs_share": world["free_sale_cost_share_of_price"],
        "release_share": _release_share,
        "nights": _nights(),
        "verdict": "ready",
        "reasons": [],
    }
