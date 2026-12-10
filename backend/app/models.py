"""API contract. `contracts/api.yaml` is generated from these models."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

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
    reports = "reports"


class TaskSource(StrEnum):
    """Where a model-lab task was scored: public real-world data or the simulated market."""

    real_data = "real data"
    synthetic = "synthetic"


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
    product_key: str | None = Field(default=None, description="Pass to the offer evaluator")
    week_start: date | None = Field(default=None, description="Pass to the offer evaluator")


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
    sellout_risk: float | None = Field(
        None, ge=0, le=1, description="Chance that at least one night of the week sells out"
    )


class OpportunityMap(BaseModel):
    source: DataSource
    product: Product
    cells: list[OpportunityCell]


class AllocationRequest(BaseModel):
    budget: float = Field(gt=0, le=1e11)


class AllocationLine(BaseModel):
    position_id: str
    instrument: Instrument
    units: int = Field(ge=0)
    price_multiplier: float = Field(gt=0, description="Selling price as a multiple of list price")
    capital: float
    incremental_profit: float


class FrontierPoint(BaseModel):
    budget: float
    risk_limit_cvar95: float | None = Field(default=None, description="None means no risk limit")
    expected_incremental_profit: float
    cvar95_loss: float
    probability_of_loss: float
    unsold_share_of_units_held: float
    missed_share_of_demand: float
    capital: float


class SolverRun(BaseModel):
    status: str
    cut_short: bool = Field(description="The time limit stopped the solver: best plan found")
    mip_gap: float | None = Field(
        default=None, description="Relative gap to the best possible plan, 0.025 = 2.5%"
    )
    time_limit_seconds: float | None = None
    seconds: float


class Allocation(BaseModel):
    source: DataSource
    method: str
    budget: float
    capital: float
    incremental_profit: float
    selected: list[str]
    left_out: list[str]
    risk_limit: float | None = Field(
        default=None, description="Cap on average loss in the worst 5%"
    )
    downside: float | None = Field(default=None, description="Average loss in the worst 5%, INR")
    binding: list[str] = Field(default=[], description="Limits that stopped further buying")
    lines: list[AllocationLine] = []
    frontier: list[FrontierPoint] = []
    solver: SolverRun | None = Field(default=None, description="Optimiser run; check cut_short")


class Outcome(BaseModel):
    """Profit over free sale across the demand scenarios, INR."""

    expected_profit: float
    profit_p50: float
    prob_loss: float = Field(ge=0, le=1)
    cvar95_loss: float = Field(description="Average loss in the worst 5%; negative is a profit")


# ----- disruption stress test ----------------------------------------------------------------
class StressAction(StrEnum):
    release = "release"
    hold = "hold"
    resell = "resell"


class StressRequest(BaseModel):
    destination: str = Field(min_length=1, max_length=80)
    starts_on: date
    ends_on: date
    demand_shock: float = Field(
        ge=0, le=3, description="Demand multiplier on affected nights: 0.6 = 40% less demand"
    )
    kind: str = Field(default="disruption", min_length=1, max_length=40)


class StressEvent(BaseModel):
    kind: str
    destination: str
    starts_on: date
    ends_on: date
    demand_shock: float


class StressPosition(BaseModel):
    id: str
    product: Product
    destination: str
    week_start: date
    units: int = Field(ge=0)
    affected: bool
    expected_profit_before: float
    expected_profit_after: float
    profit_p50_before: float
    profit_p50_after: float
    prob_loss_before: float = Field(ge=0, le=1)
    prob_loss_after: float = Field(ge=0, le=1)
    release_by: date | None = None
    recommended_action: StressAction
    release_units: int = Field(ge=0)
    reason: str


class StressResult(BaseModel):
    source: DataSource
    event: StressEvent
    as_of: date
    lots_hit: list[str]
    exposed_capital: float
    positions: list[StressPosition]
    portfolio_before: Outcome
    portfolio_after: Outcome
    cvar95_change: float = Field(description="After minus before; positive means more tail loss")
    seconds: float


# ----- contract terms ------------------------------------------------------------------------
class ChosenTerms(BaseModel):
    instrument: Instrument | None = None
    release_days_before: int | None = None


class TermOption(BaseModel):
    instrument: Instrument
    modelled: bool
    note: str | None = None
    unit_cost: float | None = None
    release_days_before: int | None = None
    release_by: date | None = None
    cancellation_terms: str | None = None
    pay_share_upfront: float | None = None
    current_terms: bool = False
    min_take_share: float | None = Field(
        default=None, description="Direct contracts: share of units paid even if unsold"
    )
    expected_profit: float | None = None
    profit_p50: float | None = None
    prob_loss: float | None = None
    cvar95_loss: float | None = None
    value_vs_chosen: float | None = Field(
        default=None, description="Expected profit against the current terms, INR"
    )


class TermValue(BaseModel):
    source: DataSource
    position_id: str
    week_start: date
    qty_per_night: int
    price_multiplier: float
    chosen: ChosenTerms
    options: list[TermOption]
    assumptions: str = Field(description="Where the contract-term assumptions are written down")


class Ask(BaseModel):
    ask: str
    value: float | None = None
    evidence: str


class PriceEvidence(BaseModel):
    target_price: str
    walk_away_price: str


class NegotiationBrief(BaseModel):
    source: DataSource
    position_id: str
    summary: str | None = Field(default=None, description="Set when there is nothing to negotiate")
    instrument: Instrument | None = None
    current_price: float | None = None
    target_price: float | None = None
    walk_away_price: float | None = None
    evidence: PriceEvidence | None = None
    ask: list[Ask] = []
    risks: list[str] = []
    assumptions: str | None = None


# ----- supplier offer ------------------------------------------------------------------------
class OfferRequest(BaseModel):
    """A supplier's offer: X units a night at cost C on terms T for the week of W."""

    week_start: date = Field(description="Any date in the week the offer covers")
    instrument: Instrument
    qty_per_night: int = Field(ge=1, le=100_000)
    unit_cost: float = Field(ge=0, le=1e9)
    product_key: str | None = Field(default=None, max_length=120)
    destination: str | None = Field(default=None, max_length=80)
    product_type: Product | None = None
    release_days_before: int | None = Field(default=None, ge=0, le=730)
    pay_share_upfront: float | None = Field(default=None, ge=0, le=1)
    price_multiplier: float = Field(default=1.0, gt=0, le=5)


class OfferVerdict(StrEnum):
    take = "take"
    decline = "decline"


class PlanImpact(BaseModel):
    replaces: Instrument | None = Field(
        default=None, description="The contract on this lot that the offer would replace"
    )
    capital_before: float
    capital_after: float
    budget: float
    within_budget: bool
    expected_profit_before: float
    expected_profit_after: float
    cvar95_loss_before: float
    cvar95_loss_after: float
    cvar95_change: float
    risk_limit: float
    within_risk_limit: bool


class OfferEvaluation(BaseModel):
    source: DataSource
    error: str | None = Field(default=None, description="Why the offer could not be scored")
    product_keys: list[str] = Field(default=[], description="Choices when the product is unclear")
    weeks: list[date] = Field(default=[], description="Weeks that can be planned")
    instruments: list[Instrument] = Field(default=[], description="Contracts modelled here")
    position_id: str | None = None
    product_key: str | None = None
    destination: str | None = None
    product: Product | None = None
    week_start: date | None = None
    instrument: Instrument | None = None
    qty_per_night: int | None = None
    units: int | None = None
    unit_cost: float | None = None
    price_multiplier: float | None = None
    release_days_before: int | None = None
    release_by: date | None = None
    refund_after_release: float | None = None
    pay_share_upfront: float | None = None
    capital: float | None = None
    expected_profit: float | None = None
    profit_p50: float | None = None
    prob_loss: float | None = None
    cvar95_loss: float | None = None
    value_vs_free_sale: float | None = Field(
        default=None, description="Expected profit of the offer minus free sale, INR"
    )
    walk_away_unit_cost: float | None = Field(
        default=None, description="Unit cost at which the offer is worth exactly free sale"
    )
    target_unit_cost: float | None = Field(
        default=None, description="Unit cost at which the worst 5% breaks even against free sale"
    )
    verdict: OfferVerdict | None = None
    plan_impact: PlanImpact | None = None
    scenarios: int | None = None
    assumptions: str | None = None


# ----- pricing -------------------------------------------------------------------------------
class Elasticity(BaseModel):
    estimate: float
    ci95: tuple[float, float]
    method: str
    nights: int


class PricePoint(BaseModel):
    price_multiplier: float
    price: float
    expected_units: float
    expected_profit: float
    profit_p10: float
    profit_p90: float


class Pricing(BaseModel):
    source: DataSource
    position_id: str
    synthetic: bool
    error: str | None = Field(default=None, description="Why there is no price grid")
    instrument: Instrument | None = None
    qty_per_night: int | None = None
    list_price: float | None = None
    elasticity: Elasticity | None = None
    recommended: PricePoint | None = None
    grid: list[PricePoint] = []
    caution: str | None = None


# ----- position monitor ----------------------------------------------------------------------
class PaceStatus(StrEnum):
    behind = "behind"
    on_track = "on_track"
    ahead = "ahead"


class MonitoredPosition(BaseModel):
    id: str
    destination: str
    week_start: date
    instrument: Instrument
    units: int = Field(ge=0)
    booked_to_date: float
    expected_to_date: Quantiles
    status: PaceStatus
    release_by: date | None = None
    days_to_release: int | None = None
    release_decision_due: bool


class StatusCounts(BaseModel):
    behind: int
    on_track: int
    ahead: int


class Monitor(BaseModel):
    source: DataSource
    as_of: date
    note: str | None = Field(default=None, description="Show above the table when set")
    positions: list[MonitoredPosition]
    counts: StatusCounts
    release_decisions_due: int


# ----- data hub ------------------------------------------------------------------------------
class RowError(BaseModel):
    row: int | None = Field(default=None, description="1 is the first data row")
    column: str | None = None
    check: str
    value: str | None = None


class Ingest(BaseModel):
    source: DataSource
    accepted: bool
    dataset_id: str | None = None
    kind: str
    file: str
    rows: int | None = None
    verdict: str | None = None
    reasons: list[str] = []
    errors: list[str] = []
    row_errors: list[RowError] = []
    missing_optional: list[str] = []
    coverage: dict[str, tuple[date | None, date | None]] | None = None


class DatasetTable(BaseModel):
    file: str
    rows: int
    coverage: dict[str, tuple[date | None, date | None]] | None = None


class Dataset(BaseModel):
    source: DataSource
    dataset_id: str
    tables: dict[str, DatasetTable]
    active: bool


class UploadedDatasets(BaseModel):
    kinds: list[str] = Field(description="Tables an upload can fill (contracts/schema.md)")
    datasets: list[Dataset]


class Rebuild(BaseModel):
    source: DataSource
    dataset_id: str
    switched: bool
    as_of: date | None = None
    verdict: str
    reasons: list[str] = []
    lots: int | None = None
    positions: int | None = None
    seconds: float | None = None


# ----- several offers at once ----------------------------------------------------------------
class OffersRequest(BaseModel):
    offers: list[OfferRequest] = Field(min_length=1, max_length=12)


class ScoredOffer(OfferEvaluation):
    index: int
    chosen: bool


class PlanState(Outcome):
    capital: float


class OfferComparison(BaseModel):
    source: DataSource
    error: str | None = None
    offers: list[ScoredOffer] = []
    chosen: list[int] = []
    before: PlanState | None = None
    after: PlanState | None = None
    budget: float | None = None
    risk_limit: float | None = None
    method: str | None = None
    seconds: float | None = None


# ----- release advice ------------------------------------------------------------------------
class ReleaseAdvice(BaseModel):
    source: DataSource
    position_id: str
    error: str | None = Field(default=None, description="Set when no contract is held")
    instrument: Instrument | None = None
    week_start: date | None = None
    booked_to_date: float | None = None
    expected_to_date: Quantiles | None = None
    release_by: date | None = None
    days_to_release: int | None = None
    current_units: int | None = None
    can_release: bool | None = None
    recommended_units: int | None = None
    release_units: int | None = None
    expected_profit_hold: float | None = None
    expected_profit_recommended: float | None = None
    expected_profit_change: float | None = None
    prob_loss_hold: float | None = None
    prob_loss_recommended: float | None = None
    effective_scenarios: float | None = None
    action: Literal["release", "hold"] | None = None
    reason: str | None = None
    method: str | None = None
    note: str | None = None


# ----- direct contracts ----------------------------------------------------------------------
class DirectCandidate(BaseModel):
    position_id: str
    product_key: str
    destination: str
    week_start: date
    current_instrument: Instrument
    current_expected_profit: float
    current_cvar95_loss: float
    direct_qty_per_night: int
    direct_unit_cost: float
    min_take_units: int
    direct_capital: float
    direct_expected_profit: float
    direct_profit_p50: float
    direct_prob_loss: float
    direct_cvar95_loss: float
    gain: float
    break_even_unit_cost: float


class DirectCandidates(BaseModel):
    source: DataSource
    synthetic: bool
    candidates: list[DirectCandidate]
    lots_checked: int
    terms: dict[str, float]
    note: str
    assumptions: str


# ----- sensitivity ---------------------------------------------------------------------------
class SensitivityRow(Outcome):
    parameter: str
    change: float
    label: str
    change_vs_baseline: float | None = None


class Sensitivity(BaseModel):
    source: DataSource
    error: str | None = None
    position_id: str | None = None
    positions: int | None = None
    rows: list[SensitivityRow] = []
    method: str | None = None


# ----- why this forecast ---------------------------------------------------------------------
class Driver(BaseModel):
    driver: str
    label: str
    effect: float
    effect_share_of_average: float | None = None
    direction: Literal["up", "down", "none"]


class Explanation(BaseModel):
    source: DataSource
    position_id: str
    error: str | None = None
    series: str | None = None
    unit: str | None = None
    average_week: float | None = None
    series_forecast_p50: float | None = None
    lot_demand_p50: float | None = None
    drivers: list[Driver] = []
    text: list[str] = []
    method: str | None = None


# ----- past events ---------------------------------------------------------------------------
class EventPreset(BaseModel):
    destination: str
    demand_shock: float
    days: int
    kind: str


class PastEvent(BaseModel):
    event_id: str
    kind: str
    name: str
    destination: str
    starts_on: date
    ends_on: date
    days: int
    demand_ratio: float
    demand_change: float
    preset: EventPreset


class DestinationRisk(BaseModel):
    destination: str
    weekly_probability: float
    past_disruptions: int
    median_demand_ratio: float | None = None


class RiskEvents(BaseModel):
    source: DataSource
    events: list[PastEvent]
    destinations: list[DestinationRisk]
    note: str | None = None


# ----- air fare outlook (public US data) -----------------------------------------------------
class FareDeparture(BaseModel):
    departure_date: date
    days_before: int
    fare: float
    p10: float
    p50: float
    p90: float
    change_p50: float
    hint: str


class FareOutlook(BaseModel):
    source: TaskSource
    error: str | None = None
    routes: list[str] = Field(default=[], description="Choices when the route is unknown")
    data: str | None = None
    currency: str | None = None
    route: str | None = None
    as_of: date | None = None
    horizon_days: int | None = None
    median_change_p50: float | None = None
    share_rising: float | None = None
    hint: str | None = None
    departures: list[FareDeparture] = []
    model: str | None = None


# ----- track record, weekly re-plan, pledges (written reports) -------------------------------
class Accuracy(BaseModel):
    lot_nights: int
    coverage_p10_p90: float
    bias: float
    wape: float


class DestinationAccuracy(Accuracy):
    destination: str
    on_target: bool


class ForecastRecord(BaseModel):
    label: str
    overall: Accuracy
    by_destination: list[DestinationAccuracy]


class SyntheticPlan(BaseModel):
    world: str
    origin: date
    planned_expected_profit: float
    true_expected_profit: float
    actual_path_profit: float


class SyntheticProfits(BaseModel):
    label: str
    plans: list[SyntheticPlan]
    true_over_planned: float
    actual_over_planned: float
    plans_with_actual_below_planned: int


class RealPlan(BaseModel):
    origin: date
    hotels: list[str]
    planned_expected_profit: float
    realised_profit: float
    forecast_coverage_p10_p90: dict[str, float]


class RealProfits(BaseModel):
    label: str
    currency: str
    plans: list[RealPlan]
    realised_over_planned: float
    plans_with_realised_below_planned: int


class ProfitRecord(BaseModel):
    synthetic: SyntheticProfits
    real_hotels: RealProfits


class TrackRecord(BaseModel):
    source: DataSource
    error: str | None = None
    forecasts: ForecastRecord | None = None
    profits: ProfitRecord | None = None


class Replan(BaseModel):
    source: DataSource
    error: str | None = None
    units: list[dict] = []
    mean_gain_true_expected_profit: float | None = None
    gain_ci95: tuple[float, float] | None = None
    units_with_gain: int | None = None
    mean_gain_actual_path: float | None = None


class PledgeResult(BaseModel):
    scope: str
    units: int
    pinball_without: float
    pinball_with: float
    change: float
    difference_ci95: tuple[float, float]
    significant: bool


class Pledges(BaseModel):
    source: DataSource
    error: str | None = None
    results: list[PledgeResult] = []


class LoginRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80, pattern=r"^[\w .@-]+$")
    password: str = Field(min_length=10, max_length=200)
    role: Literal["viewer", "buyer", "approver"] = "buyer"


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
