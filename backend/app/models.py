"""API contract. `contracts/api.yaml` is generated from these models."""

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Product(StrEnum):
    hotel = "hotel"
    air = "air"


class Instrument(StrEnum):
    free_sale = "free_sale"
    releasable_allotment = "releasable_allotment"
    guaranteed_block = "guaranteed_block"
    air_series = "air_series"
    direct_contract = "direct_contract"


class Verdict(StrEnum):
    recommend = "recommend"
    abstain = "abstain"


class DecisionAction(StrEnum):
    approve = "approve"
    override = "override"
    reject = "reject"


class DataSource(StrEnum):
    sample = "sample"
    synthetic = "synthetic"
    uploaded = "uploaded"


class Quantiles(BaseModel):
    p10: float = Field(ge=0)
    p50: float = Field(ge=0)
    p90: float = Field(ge=0)


class Position(BaseModel):
    id: str
    product: Product
    destination: str
    name: str
    travel_start: date
    travel_end: date
    verdict: Verdict
    instrument: Instrument
    units: int = Field(ge=0, description="Room nights or seats")
    unit_cost: float = Field(ge=0)
    sell_price: float = Field(ge=0)
    capital: float = Field(ge=0, description="Money at commitment, INR")
    incremental_profit: float = Field(description="Expected profit above free sale, INR")
    downside: float = Field(ge=0, description="Average loss in the worst 5% of scenarios, INR")
    demand: Quantiles
    release_by: date | None = None
    reasons: list[str]
    missing_data: list[str] = []


class PacePoint(BaseModel):
    days_before: int = Field(ge=0)
    booked: float | None = None
    forecast: Quantiles | None = None


class PositionDetail(BaseModel):
    source: DataSource
    position: Position
    pace: list[PacePoint]


class Portfolio(BaseModel):
    source: DataSource
    as_of: date
    budget: float = Field(gt=0)
    capital: float
    incremental_profit: float
    downside: float
    positions: list[Position]


class OpportunityCell(BaseModel):
    destination: str
    week_start: date
    pressure: float = Field(ge=0, description="Median demand divided by bookable supply")


class OpportunityMap(BaseModel):
    source: DataSource
    product: Product
    cells: list[OpportunityCell]


class AllocationRequest(BaseModel):
    budget: float = Field(gt=0, le=1e11)


class Allocation(BaseModel):
    source: DataSource
    method: str
    budget: float
    capital: float
    incremental_profit: float
    selected: list[str]
    left_out: list[str]


class LoginRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class DecisionRequest(BaseModel):
    action: DecisionAction
    reason: str = Field(min_length=5, max_length=500)
    units: int | None = Field(default=None, ge=0, le=1_000_000)


class DecisionRecord(DecisionRequest):
    actor: str
    sequence: int
    position_id: str
    recorded_at: datetime
    snapshot_hash: str
    previous_hash: str
    record_hash: str


class Ledger(BaseModel):
    intact: bool
    records: list[DecisionRecord]
