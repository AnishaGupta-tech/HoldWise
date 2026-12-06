"""Boundary between the product and the models. The ML track implements `Engine`."""

import threading
from datetime import date
from typing import Protocol

from app import sample
from app.models import (
    Allocation,
    DataSource,
    OpportunityMap,
    Portfolio,
    PositionDetail,
    Product,
    Verdict,
)


class Engine(Protocol):
    def portfolio(self) -> Portfolio: ...
    def position(self, position_id: str) -> PositionDetail | None: ...
    def opportunities(self, product: Product) -> OpportunityMap: ...
    def allocate(self, budget: float) -> Allocation: ...


class ModelEngine:
    """The ML track's engine (engine/service.py) behind the same interface."""

    def __init__(self) -> None:
        from engine.service import ModelEngine as Impl

        self.impl = Impl()
        self.lock = threading.Lock()  # the optimiser is heavy: one solve at a time

    def warm_up(self) -> None:
        """Load the planning inputs so that the first allocation is not slow."""
        from engine import service

        with self.lock:
            service._planning_inputs()

    @staticmethod
    def _readable(position: dict) -> dict:
        """Show the week as a date people read ("week of 22 Jun 2026")."""
        name, _, week = position["name"].partition(", week of ")
        shown = date.fromisoformat(week).strftime("%-d %b %Y") if week else ""
        return {**position, "name": f"{name}, week of {shown}" if week else position["name"]}

    def portfolio(self) -> Portfolio:
        raw = self.impl.portfolio()
        raw["positions"] = [self._readable(p) for p in raw["positions"]]
        return Portfolio.model_validate(raw)

    def position(self, position_id: str) -> PositionDetail | None:
        found = self.impl.position(position_id)
        if not found:
            return None
        found["position"] = self._readable(found["position"])
        return PositionDetail.model_validate(found)

    def opportunities(self, product: Product) -> OpportunityMap:
        return OpportunityMap.model_validate(self.impl.opportunities(product.value))

    def allocate(self, budget: float) -> Allocation:
        with self.lock:
            return Allocation.model_validate(self.impl.allocate(budget))


class SampleEngine:
    """Placeholder. Its allocation is a simple ranking, not the optimiser."""

    def portfolio(self) -> Portfolio:
        positions = sample.POSITIONS
        return Portfolio(
            source=DataSource.sample,
            as_of=sample.AS_OF,
            budget=sample.BUDGET,
            capital=sum(p.capital for p in positions),
            incremental_profit=sum(p.incremental_profit for p in positions),
            # A plain sum ignores diversification; the real engine measures it jointly.
            downside=sum(p.downside for p in positions),
            positions=positions,
        )

    def position(self, position_id: str) -> PositionDetail | None:
        for item in sample.POSITIONS:
            if item.id == position_id:
                return PositionDetail(
                    source=DataSource.sample, position=item, pace=sample.pace(item)
                )
        return None

    def opportunities(self, product: Product) -> OpportunityMap:
        return OpportunityMap(
            source=DataSource.sample, product=product, cells=sample.opportunity_cells(product)
        )

    def allocate(self, budget: float) -> Allocation:
        candidates = [
            p
            for p in sample.POSITIONS
            if p.verdict is Verdict.recommend and p.capital > 0 and p.incremental_profit > 0
        ]
        candidates.sort(key=lambda p: p.incremental_profit / p.capital, reverse=True)
        selected, spent, profit = [], 0.0, 0.0
        for item in candidates:
            if spent + item.capital <= budget:
                selected.append(item.id)
                spent += item.capital
                profit += item.incremental_profit
        return Allocation(
            source=DataSource.sample,
            method="placeholder ranking by profit per rupee",
            budget=budget,
            capital=spent,
            incremental_profit=profit,
            selected=selected,
            left_out=[p.id for p in candidates if p.id not in selected],
        )
