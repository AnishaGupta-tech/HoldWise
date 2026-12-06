"""Engine for the backend: portfolio, positions, opportunities and allocation from the models.

Returns plain dicts shaped like the response models in contracts/api.yaml (Portfolio,
PositionDetail, OpportunityMap, Allocation), so the backend can wrap them with
`Model.model_validate(...)` without this package importing backend code. Every response is
marked `source: synthetic`.

Reads data/processed/engine/plan_seed0.parquet and ml/reports/allocation_synthetic.json, both
written by `uv run python -m engine.backtest`.
"""

import json
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from engine import backtest, plan
from ml import synth

PLAN = backtest.OUT / "plan_seed0.parquet"
REPORT = Path(__file__).resolve().parents[1] / "ml" / "reports" / "allocation_synthetic.json"
SEED, ORIGIN = 0, backtest.ORIGINS[-1]


def _money(x: float) -> float:
    return round(float(x), 2)


def _reasons(row) -> list[str]:
    if row["option"] == "free_sale":
        return ["No contract earns more than free sale after risk; keep selling on free sale."]
    out = [
        f"Expected profit over free sale: INR {row['expected_profit']:,.0f}.",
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


class ModelEngine:
    """Implements the backend's Engine interface: portfolio, position, opportunities, allocate."""

    def __init__(self, plan_path: Path = PLAN, report_path: Path = REPORT):
        self.plan = pd.read_parquet(plan_path)
        self.report = json.loads(report_path.read_text())
        self.unit = next(
            r
            for r in self.report["by_unit"]
            if r["model"] == "milp_cvar" and r["seed"] == SEED and r["origin"] == str(ORIGIN.date())
        )

    def _position(self, row) -> dict:
        week = pd.Timestamp(row["week"])
        release = plan.release_date(row["option"], week)
        return {
            "id": row["lot_id"],
            "product": row["product_type"],
            "destination": row["destination"],
            "name": f"{row['product_key'].split(':')[0]}, week of {week.date()}",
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
            "release_by": str(release.date()) if release is not None else None,
            "reasons": _reasons(row),
            "missing_data": [],
        }

    def portfolio(self) -> dict:
        bought = self.plan[self.plan["option"] != "free_sale"].sort_values(
            "expected_profit", ascending=False
        )
        return {
            "source": "synthetic",
            "as_of": str(ORIGIN.date()),
            "budget": _money(self.unit["budget"]),
            "capital": _money(bought["capital"].sum()),
            "incremental_profit": _money(self.unit["planned_expected_profit"]),
            "downside": _money(max(0.0, self.unit["planned_cvar95_loss"])),
            "positions": [self._position(r) for _, r in bought.iterrows()],
        }

    def position(self, position_id: str) -> dict | None:
        match = self.plan[self.plan["lot_id"] == position_id]
        if match.empty:
            return None
        row = match.iloc[0]
        return {"source": "synthetic", "position": self._position(row), "pace": self._pace(row)}

    def _pace(self, row) -> list[dict]:
        """Forecast units on the books by days before travel: weekly demand quantiles times the
        share usually booked by then (from past bookings)."""
        curve = _booking_curve(row["product_type"])
        days_out = (pd.Timestamp(row["week"]) - ORIGIN).days
        return [
            {
                "days_before": days,
                "booked": None,
                "forecast": {
                    q: round(float(row[f"demand_{q}"]) * curve(days), 1)
                    for q in ("p10", "p50", "p90")
                },
            }
            for days in range(days_out // 7 * 7, -1, -7)
        ]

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
        return {"source": "synthetic", "product": product, "cells": cells}

    def allocate(self, budget: float) -> dict:
        p = _planning_inputs()
        cands, limit = p["cands"], backtest.RISK_SHARE * budget
        chosen = plan.optimise(cands, p["profits"], budget, limit, time_limit=60)
        picked = cands.loc[chosen]
        profit = p["profits"][chosen].sum(axis=0) if chosen else np.zeros(plan.SCENARIOS)
        capital = float(picked["capital"].sum())
        positive = set(cands.loc[cands["expected_profit"] > 0, "lot_id"])
        binding = []
        if capital > 0.99 * budget:
            binding.append("budget")
        if chosen and plan.cvar_loss(profit) > 0.99 * limit:
            binding.append("risk limit (CVaR95)")
        return {
            "source": "synthetic",
            "method": "mixed-integer optimiser with CVaR95 limit (HiGHS)",
            "budget": _money(budget),
            "capital": _money(capital),
            "incremental_profit": _money(profit.mean()),
            "selected": picked["lot_id"].tolist(),
            "left_out": sorted(positive - set(picked["lot_id"])),
            # Proposed additions to the contract (see the api.yaml review).
            "risk_limit": _money(limit),
            "downside": _money(max(0.0, plan.cvar_loss(profit))),
            "binding": binding,
            "lines": [
                {
                    "position_id": r["lot_id"],
                    "instrument": r["option"],
                    "units": int(r["qty"]) * 7,
                    "price_multiplier": float(r["multiplier"]),
                    "capital": _money(r["capital"]),
                    "incremental_profit": _money(r["expected_profit"]),
                }
                for _, r in picked.iterrows()
            ],
            "frontier": self.report.get("frontier", []),
        }


@cache
def _planning_inputs() -> dict:
    return backtest.plan_all(SEED, ORIGIN)


@cache
def _booking_curve(product_type: str):
    bookings = synth.load(SEED, "bookings")
    past = bookings[
        (bookings["travel_date"] < ORIGIN)
        & (bookings["status"] != "cancelled")
        & (bookings["product_type"] == product_type)
    ]
    lead = np.sort((past["travel_date"] - past["booked_at"].dt.tz_localize(None)).dt.days)
    return lambda days: float(1 - np.searchsorted(lead, days, side="right") / len(lead))
