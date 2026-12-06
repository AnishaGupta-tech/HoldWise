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
            timeout=30,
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
        if not position_id.replace("-", "").isalnum():
            raise ValueError("invalid position id")
        return call("GET", f"/api/positions/{position_id}")

    @server.tool()
    def get_opportunities(product: Literal["hotel", "air"] = "hotel") -> dict:
        """Demand pressure by destination and week."""
        return call("GET", "/api/opportunities", params={"product": product})

    @server.tool()
    def plan_allocation(budget_inr: float) -> dict:
        """Plan within a maximum budget in INR. Commits nothing. Needs the buyer role."""
        return call("POST", "/api/allocations", json={"budget": budget_inr})

    @server.tool()
    def get_decisions() -> dict:
        """The decision ledger and whether its chain check passes."""
        return call("GET", "/api/decisions")

    return server


if __name__ == "__main__":
    create_server().run()
