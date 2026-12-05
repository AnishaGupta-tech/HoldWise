import json
import sqlite3
from pathlib import Path

import pytest
from app.main import create_app
from fastapi.testclient import TestClient

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
DECISION = {"action": "approve", "actor": "tester", "reason": "terms look acceptable"}


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(ledger_path=tmp_path / "ledger.sqlite"))


def test_portfolio_totals_match_positions(client):
    body = client.get("/api/portfolio").json()
    assert body["source"] == "sample"
    assert body["capital"] == sum(p["capital"] for p in body["positions"])
    assert body["capital"] <= body["budget"]


@pytest.mark.parametrize("budget", [1, 100_000, 900_000, 2_000_000, 50_000_000])
def test_allocation_never_exceeds_budget(client, budget):
    body = client.post("/api/allocations", json={"budget": budget}).json()
    assert body["capital"] <= budget


def test_invalid_input_is_rejected(client):
    assert client.post("/api/allocations", json={"budget": -1}).status_code == 422
    assert client.get("/api/positions/nope").status_code == 404
    short = {**DECISION, "reason": "ok"}
    assert client.post("/api/positions/HTL-DXB-01/decisions", json=short).status_code == 422


def test_ledger_chains_and_detects_tampering(client, tmp_path):
    for _ in range(3):
        assert client.post("/api/positions/HTL-DXB-01/decisions", json=DECISION).status_code == 201
    ledger = client.get("/api/decisions").json()
    assert ledger["intact"] and len(ledger["records"]) == 3
    with sqlite3.connect(tmp_path / "ledger.sqlite") as db:
        db.execute(
            "update decisions set body = replace(body, 'approve', 'reject') where sequence=2"
        )
    assert client.get("/api/decisions").json()["intact"] is False


def test_committed_contract_is_current(client):
    committed = json.loads((CONTRACTS / "openapi.json").read_text())
    assert committed == client.get("/openapi.json").json(), "run `make contracts`"


def test_abstention_cannot_be_approved(client):
    body = {"action": "approve", "actor": "Reviewer", "reason": "Looks fine"}
    assert client.post("/api/positions/HTL-BKK-06/decisions", json=body).status_code == 422
    assert client.get("/api/decisions").json()["records"] == []
