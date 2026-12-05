"""HTTP API. Authentication is not implemented yet: run locally only."""

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException

from app.engine import Engine, SampleEngine
from app.ledger import DecisionLedger
from app.models import (
    Allocation,
    AllocationRequest,
    DecisionAction,
    DecisionRecord,
    DecisionRequest,
    Ledger,
    OpportunityMap,
    Portfolio,
    PositionDetail,
    Product,
    Verdict,
)

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "processed" / "ledger.sqlite"


def create_app(engine: Engine | None = None, ledger_path: Path | None = None) -> FastAPI:
    engine = engine or SampleEngine()
    ledger = DecisionLedger(ledger_path or Path(os.getenv("LEDGER_PATH", DEFAULT_DB)))
    app = FastAPI(title="Inventory Desk API", version="0.1.0")

    def find(position_id: str) -> PositionDetail:
        detail = engine.position(position_id)
        if detail is None:
            raise HTTPException(404, "Unknown position")
        return detail

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/portfolio", operation_id="getPortfolio")
    def portfolio() -> Portfolio:
        return engine.portfolio()

    @app.get("/api/positions/{position_id}", operation_id="getPosition")
    def position(position_id: str) -> PositionDetail:
        return find(position_id)

    @app.get("/api/opportunities", operation_id="getOpportunities")
    def opportunities(product: Product = Product.hotel) -> OpportunityMap:
        return engine.opportunities(product)

    @app.post("/api/allocations", operation_id="createAllocation")
    def allocate(request: AllocationRequest) -> Allocation:
        return engine.allocate(request.budget)

    @app.post("/api/positions/{position_id}/decisions", status_code=201, operation_id="decide")
    def decide(position_id: str, request: DecisionRequest) -> DecisionRecord:
        detail = find(position_id)
        abstained = detail.position.verdict is Verdict.abstain
        if abstained and request.action is DecisionAction.approve:
            raise HTTPException(422, "There is no recommendation to approve")
        return ledger.append(detail, request)

    @app.get("/api/decisions", operation_id="getLedger")
    def decisions() -> Ledger:
        return ledger.read()

    return app


app = create_app()
