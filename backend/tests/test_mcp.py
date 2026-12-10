import asyncio
import json

import pytest
from app.auth import Role
from app.main import create_app
from app.mcp_server import create_server
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError


def build(tmp_path, role):
    app = create_app(
        ledger_path=tmp_path / "l.sqlite", users_path=tmp_path / "u.sqlite", web_dir=tmp_path
    )
    app.state.users.save("assistant", role, "correct-horse-battery")
    http = TestClient(
        app, headers={"Authorization": f"Bearer {app.state.users.issue('assistant')}"}
    )
    return create_server(http)


def run(server, name, arguments):
    return asyncio.run(server.call_tool(name, arguments))


def test_only_read_and_plan_tools_are_exposed(tmp_path):
    names = {t.name for t in asyncio.run(build(tmp_path, Role.viewer).list_tools())}
    assert names == {
        "get_portfolio",
        "get_position",
        "get_opportunities",
        "plan_allocation",
        "get_decisions",
        "get_monitor",
        "stress_test",
        "get_contract_terms",
        "get_negotiation_brief",
        "get_price_grid",
        "evaluate_offer",
        "compare_offers",
        "get_release_advice",
        "explain_forecast",
        "get_direct_contract_candidates",
        "get_sensitivity",
        "get_past_events",
        "get_fare_outlook",
        "get_track_record",
    }


def test_tools_return_api_data(tmp_path):
    result = run(build(tmp_path, Role.buyer), "plan_allocation", {"budget_inr": 2_000_000})
    assert not result.is_error
    assert json.loads(result.content[0].text)["capital"] <= 2_000_000


def test_role_limits_apply_to_assistants(tmp_path):
    server = build(tmp_path, Role.viewer)
    with pytest.raises(ToolError, match="403"):
        run(server, "plan_allocation", {"budget_inr": 2_000_000})


def test_model_desks_report_when_the_engine_lacks_them(tmp_path):
    server = build(tmp_path, Role.viewer)
    with pytest.raises(ToolError, match="503"):
        run(server, "get_monitor", {})
    with pytest.raises(ToolError, match="between 0 and 100"):
        run(
            server,
            "stress_test",
            {
                "destination": "Dubai",
                "starts_on": "2026-06-01",
                "ends_on": "2026-06-07",
                "demand_drop_percent": 140,
            },
        )
