"""Assistant access over the Model Context Protocol. Read and plan only: no tool records a decision.

Needs INVENTORY_API (default http://127.0.0.1:8000) and INVENTORY_TOKEN
(from `python -m app.users token NAME`). The token's role limits what works.
"""

import os
from typing import Any, Literal

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


def create_server(http: httpx.Client | None = None) -> MCPServer:
    if http is None:
        http = httpx.Client(
            base_url=os.getenv("INVENTORY_API", "http://127.0.0.1:8000"),
            headers={"Authorization": f"Bearer {os.environ['INVENTORY_TOKEN']}"},
            timeout=60,  # the first fare outlook fits a model
        )

    def call(method: str, path: str, **kwargs) -> Any:
        response = http.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise ToolError(f"API error {response.status_code}: {response.text[:200]}")
        return response.json()

    server = MCPServer(
        "inventory-desk",
        instructions="Inventory positions, demand pressure and budget plans. Check the `source` "
        "field: `sample` figures are hand-written and not model output. Decisions can only be "
        "recorded by a person in the web app.",
    )

    @server.tool()
    def get_portfolio() -> dict:
        """All positions with capital, expected profit above free sale and downside, in INR."""
        return call("GET", "/api/portfolio")

    @server.tool()
    def get_position(position_id: str) -> dict:
        """One position with its reasons and booking pace."""
        return call("GET", f"/api/positions/{lot(position_id)}")

    @server.tool()
    def get_opportunities(product: Literal["hotel", "air"] = "hotel") -> dict:
        """Demand pressure by destination and week."""
        return call("GET", "/api/opportunities", params={"product": product})

    @server.tool()
    def plan_allocation(budget_inr: float) -> dict:
        """Plan within a maximum budget in INR. Commits nothing. Needs the buyer role."""
        return call("POST", "/api/allocations", json={"budget": budget_inr})

    def lot(position_id: str) -> str:
        if not position_id.replace("-", "").isalnum():
            raise ToolError("invalid position id")
        return position_id

    @server.tool()
    def get_monitor() -> dict:
        """Held positions against expected pace (behind / on_track / ahead) and release
        decisions due within 14 days."""
        return call("GET", "/api/monitor")

    @server.tool()
    def stress_test(
        destination: str, starts_on: str, ends_on: str, demand_drop_percent: float
    ) -> dict:
        """What-if: demand falls by `demand_drop_percent` (40 = 40% less) on nights between
        `starts_on` and `ends_on` (ISO dates) in `destination`. Returns before/after profit per
        position and a recommended action (release / hold / resell). Changes nothing."""
        if not 0 <= demand_drop_percent <= 100:
            raise ToolError("demand_drop_percent must be between 0 and 100")
        body = {
            "destination": destination,
            "starts_on": starts_on,
            "ends_on": ends_on,
            "demand_shock": 1 - demand_drop_percent / 100,
        }
        return call("POST", "/api/stress", json=body)

    @server.tool()
    def get_contract_terms(position_id: str) -> dict:
        """Each contract option for one position, valued against its current terms in INR.
        Contract terms are assumptions in the simulated market."""
        return call("GET", f"/api/positions/{lot(position_id)}/terms")

    @server.tool()
    def get_negotiation_brief(position_id: str) -> dict:
        """Target and walk-away unit cost, ranked asks with evidence, and risks."""
        return call("GET", f"/api/positions/{lot(position_id)}/negotiation")

    @server.tool()
    def evaluate_offer(
        week_start: str,
        instrument: Literal["releasable_allotment", "guaranteed_block", "air_series"],
        qty_per_night: int,
        unit_cost: float,
        destination: str | None = None,
        product_type: Literal["hotel", "air"] | None = None,
        product_key: str | None = None,
        release_days_before: int | None = None,
        pay_share_upfront: float | None = None,
    ) -> dict:
        """Should we take a supplier's offer? Scores it against free sale and the current plan:
        value in INR, walk-away unit cost, take/decline, and the plan's capital and tail loss
        before and after. Name the product by `product_key` or by `destination` plus
        `product_type`. If the answer has an `error`, it lists the valid choices. Commits
        nothing."""
        body = {
            "week_start": week_start,
            "instrument": instrument,
            "qty_per_night": qty_per_night,
            "unit_cost": unit_cost,
            "destination": destination,
            "product_type": product_type,
            "product_key": product_key,
            "release_days_before": release_days_before,
            "pay_share_upfront": pay_share_upfront,
        }
        return call("POST", "/api/offers/evaluate", json=body)

    @server.tool()
    def get_price_grid(position_id: str) -> dict:
        """Expected units and profit at each selling price. Elasticity is validated on
        synthetic data only: pass on the `caution` field."""
        return call("GET", f"/api/positions/{lot(position_id)}/pricing")

    @server.tool()
    def compare_offers(offers: list[dict]) -> dict:
        """Pick the best set of 1 to 12 supplier offers within budget and risk limit. Each offer
        takes the same fields as `evaluate_offer`. Commits nothing."""
        return call("POST", "/api/offers/compare", json={"offers": offers})

    @server.tool()
    def get_release_advice(position_id: str) -> dict:
        """Whether to hand units back on a held contract, given bookings to date."""
        return call("GET", f"/api/positions/{lot(position_id)}/release-advice")

    @server.tool()
    def explain_forecast(position_id: str) -> dict:
        """What drives the demand forecast for one position."""
        return call("GET", f"/api/positions/{lot(position_id)}/explanation")

    @server.tool()
    def get_direct_contract_candidates() -> dict:
        """Hotel lots where a direct contract would pay. Its terms are ASSUMED: pass on the
        `note` and each row's `break_even_unit_cost`."""
        return call("GET", "/api/direct-contracts")

    @server.tool()
    def get_sensitivity(position_id: str | None = None) -> dict:
        """Profit when unit cost, free-sale cost or release days move by 10%, for one position
        or the whole portfolio."""
        params = {"position_id": lot(position_id)} if position_id else {}
        return call("GET", "/api/sensitivity", params=params)

    @server.tool()
    def get_past_events() -> dict:
        """Past disruptions and festivals with their measured demand change (simulated)."""
        return call("GET", "/api/risk-events")

    @server.tool()
    def get_fare_outlook(route: str) -> dict:
        """Fares seven days ahead on a US route such as DFW-ORD, in US dollars. REAL DATA,
        public, research and education use only, not TBO data."""
        if not route.replace("-", "").isalnum():
            raise ToolError("invalid route")
        return call("GET", f"/api/fares/{route}")

    @server.tool()
    def get_track_record() -> dict:
        """How past forecasts and planned profits compare with what happened."""
        return call("GET", "/api/track-record")

    @server.tool()
    def get_decisions() -> dict:
        """The decision ledger and whether its chain check passes."""
        return call("GET", "/api/decisions")

    return server


if __name__ == "__main__":
    create_server().run()
