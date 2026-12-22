"""Boundary between the product and the models. The ML track implements `Engine`."""

import logging
import threading
import time
from datetime import date
from pathlib import Path
from typing import Protocol

import pandas as pd

from app import sample
from app.models import (
    Allocation,
    Dataset,
    DataSource,
    DirectCandidates,
    Explanation,
    FareOutlook,
    Ingest,
    Monitor,
    NegotiationBrief,
    OfferComparison,
    OfferEvaluation,
    OfferRequest,
    OpportunityMap,
    Pledges,
    Portfolio,
    PositionDetail,
    Pricing,
    Product,
    Rebuild,
    ReleaseAdvice,
    Replan,
    RiskEvents,
    Sensitivity,
    StressRequest,
    StressResult,
    TermValue,
    TrackRecord,
    Verdict,
)


class Unavailable(RuntimeError):
    """The running engine cannot answer this (the sample engine has no models)."""


class Engine(Protocol):
    def portfolio(self) -> Portfolio: ...
    def position(self, position_id: str) -> PositionDetail | None: ...
    def opportunities(self, product: Product) -> OpportunityMap: ...
    def allocate(self, budget: float) -> Allocation: ...
    def stress(self, request: StressRequest) -> StressResult: ...
    def term_value(self, position_id: str) -> TermValue | None: ...
    def negotiation(self, position_id: str) -> NegotiationBrief | None: ...
    def evaluate_offer(self, request: OfferRequest) -> OfferEvaluation: ...
    def evaluate_offers(self, requests: list[OfferRequest]) -> OfferComparison: ...
    def release_advice(self, position_id: str) -> ReleaseAdvice | None: ...
    def direct_contract_candidates(self) -> DirectCandidates: ...
    def sensitivity(self, position_id: str | None) -> Sensitivity: ...
    def explain(self, position_id: str) -> Explanation | None: ...
    def risk_events(self) -> RiskEvents: ...
    def fare_outlook(self, route: str) -> FareOutlook: ...
    def track_record(self) -> TrackRecord: ...
    def replan(self) -> Replan: ...
    def pledges(self) -> Pledges: ...
    def pricing(self, position_id: str) -> Pricing | None: ...
    def monitor(self) -> Monitor: ...
    def ingest(self, path: str, kind: str, dataset_id: str | None) -> Ingest: ...
    def datasets(self) -> list[Dataset]: ...
    def rebuild(self, dataset_id: str) -> Rebuild: ...
    def upload_kinds(self) -> list[str]: ...


def _known(raw: dict) -> dict | None:
    """The model engine answers an unknown lot id with {"error": "unknown lot"}."""
    return None if raw.get("error") == "unknown lot" else raw


# Other canonical tables are checked on upload but nothing is built from them.
UPLOAD_KINDS = ["bookings", "inventory_snapshots", "supplier_terms"]


def _offer_arguments(request: OfferRequest) -> dict:
    return request.model_dump(mode="json")


def _foreign_currencies(path: str) -> list[str]:
    """Currency codes other than INR in the file: every screen shows money in rupees."""
    try:
        if path.lower().endswith(".csv"):
            table = pd.read_csv(path, usecols=lambda c: c == "currency")
        else:
            table = pd.read_parquet(path, columns=["currency"])
        codes = table["currency"].dropna().astype(str).str.strip().str.upper()
    except (ValueError, KeyError, OSError):  # no column or unreadable: the engine reports it
        return []
    return sorted(set(codes) - {"INR", ""})[:5]


class ModelEngine:
    """The ML track's engine (engine/service.py) behind the same interface."""

    def __init__(self) -> None:
        from engine.service import ModelEngine as Impl

        self.impl = Impl()
        self.lock = threading.Lock()  # the optimiser is heavy: one solve at a time
        self.fares_lock = threading.Lock()  # separate: fares do not touch the planning inputs
        self._monitor: Monitor | None = None  # same as-of date and data give the same answer

    def warm_up(self) -> None:
        """Load the planning inputs so that the first allocation is not slow."""
        from engine import service

        with self.lock:
            service._planning_inputs()
            self.impl.ctx()  # supplier desk and negotiation brief use it; a cold build takes ~20 s
            service._nights()
        self.monitor()  # the position monitor and action inbox open instantly
        try:  # the fare outlook fits a model on 1.6 m rows at its first call; do it now
            self.fare_outlook("DFW-ORD")
        except Exception:  # the screen still works, only its first call is slow
            logging.getLogger(__name__).exception("fare outlook warm-up failed")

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

    def stress(self, request: StressRequest) -> StressResult:
        raw = self.impl.stress(
            request.destination,
            request.starts_on.isoformat(),
            request.ends_on.isoformat(),
            request.demand_shock,
            kind=request.kind,
        )
        return StressResult.model_validate(raw)

    def term_value(self, position_id: str) -> TermValue | None:
        raw = _known(self.impl.term_value(position_id))
        return None if raw is None else TermValue.model_validate(raw)

    def negotiation(self, position_id: str) -> NegotiationBrief | None:
        raw = _known(self.impl.negotiation(position_id))
        return None if raw is None else NegotiationBrief.model_validate(raw)

    def evaluate_offer(self, request: OfferRequest) -> OfferEvaluation:
        return OfferEvaluation.model_validate(
            self.impl.evaluate_offer(**_offer_arguments(request))
        )

    def evaluate_offers(self, requests: list[OfferRequest]) -> OfferComparison:
        raw = self.impl.evaluate_offers([_offer_arguments(r) for r in requests])
        return OfferComparison.model_validate(raw)

    def release_advice(self, position_id: str) -> ReleaseAdvice | None:
        if self.impl.position(position_id) is None:
            return None
        return ReleaseAdvice.model_validate(self.impl.release_advice(position_id))

    def direct_contract_candidates(self) -> DirectCandidates:
        return DirectCandidates.model_validate(self.impl.direct_contract_candidates())

    def sensitivity(self, position_id: str | None) -> Sensitivity:
        return Sensitivity.model_validate(self.impl.sensitivity(position_id))

    def explain(self, position_id: str) -> Explanation | None:
        with self.lock:  # the first call fits a model
            raw = _known(self.impl.explain(position_id))
        return None if raw is None else Explanation.model_validate(raw)

    def risk_events(self) -> RiskEvents:
        return RiskEvents.model_validate(self.impl.risk_events())

    def fare_outlook(self, route: str) -> FareOutlook:
        with self.fares_lock:  # the first call fits a model on 1.6 m rows
            return FareOutlook.model_validate(self.impl.fare_outlook(route))

    def track_record(self) -> TrackRecord:
        return TrackRecord.model_validate(self.impl.track_record())

    def replan(self) -> Replan:
        return Replan.model_validate(self.impl.replan())

    def pledges(self) -> Pledges:
        return Pledges.model_validate(self.impl.pledges())

    def pricing(self, position_id: str) -> Pricing | None:
        raw = _known(self.impl.pricing(position_id))
        return None if raw is None else Pricing.model_validate(raw)

    def monitor(self) -> Monitor:
        if self._monitor is None:
            self._monitor = Monitor.model_validate(self.impl.monitor())
        return self._monitor

    def ingest(self, path: str, kind: str, dataset_id: str | None) -> Ingest:
        if other := _foreign_currencies(path):
            return Ingest(
                source=DataSource.uploaded,
                accepted=False,
                kind=kind,
                file=Path(path).name,
                errors=[f"Amounts must be in rupees (INR). This file has {', '.join(other)}"],
            )
        return Ingest.model_validate(self.impl.ingest(path, kind, dataset_id))

    def datasets(self) -> list[Dataset]:
        return [Dataset.model_validate(d) for d in self.impl.datasets()]

    def rebuild(self, dataset_id: str) -> Rebuild:
        start = time.perf_counter()
        with self.lock:  # swaps the planning inputs: no solve may run meanwhile
            result = Rebuild.model_validate(self.impl.rebuild(dataset_id))
            self._monitor = None
        # What the user waited, including any wait for the warm-up or a solve to finish.
        if result.seconds is not None:
            result.seconds = round(time.perf_counter() - start, 1)
        return result

    def upload_kinds(self) -> list[str]:
        from ml.data import canonical

        return [k for k in UPLOAD_KINDS if k in canonical.tables()]


class SampleEngine:
    """Placeholder. Its allocation is a simple ranking, not the optimiser. The desks that need
    the models (stress, terms, pricing, monitor, data hub) are unavailable."""

    def _none(self, *_args, **_kwargs):
        raise Unavailable("This needs the model engine. Start the API with ENGINE=model")

    stress = term_value = negotiation = pricing = monitor = evaluate_offer = _none
    evaluate_offers = release_advice = direct_contract_candidates = sensitivity = _none
    explain = risk_events = fare_outlook = track_record = replan = pledges = _none
    ingest = datasets = rebuild = upload_kinds = _none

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
