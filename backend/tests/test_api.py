import json
import sqlite3
from pathlib import Path

import pytest
from app.auth import Role
from app.main import create_app
from app.models import Product
from fastapi.testclient import TestClient

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
DECISION = {"action": "approve", "reason": "terms look acceptable"}
PASSWORD = "correct-horse-battery"


@pytest.fixture
def app(tmp_path):
    app = create_app(
        ledger_path=tmp_path / "ledger.sqlite",
        users_path=tmp_path / "users.sqlite",
        web_dir=tmp_path / "web",
    )
    for role in Role:
        app.state.users.save(role.value, role, PASSWORD)
    return app


def sign_in(app, name):
    client = TestClient(app)
    response = client.post("/api/login", json={"name": name, "password": PASSWORD})
    assert response.status_code == 200
    return client


@pytest.fixture
def client(app):
    return sign_in(app, "approver")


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
    body = {"action": "approve", "reason": "Looks fine"}
    assert client.post("/api/positions/HTL-BKK-06/decisions", json=body).status_code == 422
    assert client.get("/api/decisions").json()["records"] == []


@pytest.mark.parametrize(
    "path", ["/api/portfolio", "/api/positions/HTL-DXB-01", "/api/opportunities", "/api/decisions"]
)
def test_reading_needs_sign_in(app, path):
    assert TestClient(app).get(path).status_code == 401


def test_roles_limit_actions(app):
    viewer, buyer = sign_in(app, "viewer"), sign_in(app, "buyer")
    budget = {"budget": 1_000_000}
    assert viewer.post("/api/allocations", json=budget).status_code == 403
    assert buyer.post("/api/allocations", json=budget).status_code == 200
    assert buyer.post("/api/positions/HTL-DXB-01/decisions", json=DECISION).status_code == 403


def test_actor_comes_from_the_session(client):
    body = {**DECISION, "actor": "someone else"}
    record = client.post("/api/positions/HTL-DXB-01/decisions", json=body).json()
    assert record["actor"] == "approver"


def test_logout_ends_the_session(client):
    token = client.cookies["session"]
    assert client.post("/api/logout").status_code == 204
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/me", headers=headers).status_code == 401


def test_repeated_failures_lock_the_account(app):
    client = TestClient(app)
    wrong = {"name": "viewer", "password": "wrong-password"}
    assert [client.post("/api/login", json=wrong).status_code for _ in range(6)] == [401] * 5 + [
        429
    ]
    right = {"name": "viewer", "password": PASSWORD}
    assert client.post("/api/login", json=right).status_code == 429


def test_site_files_cannot_escape_the_web_folder(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("home")
    (tmp_path / "secret.txt").write_text("secret")
    client = TestClient(
        create_app(ledger_path=tmp_path / "l.sqlite", users_path=tmp_path / "u.sqlite", web_dir=web)
    )
    assert client.get("/%2e%2e/secret.txt").text == "home"
    assert client.get("/radar").text == "home"
    assert client.get("/api/nothing").status_code == 404


def _model_engine():
    from app.engine import ModelEngine

    try:
        return ModelEngine()
    except (ImportError, FileNotFoundError, StopIteration):
        pytest.skip("run `uv run python -m engine.backtest` first")


def test_model_engine_matches_the_contract(tmp_path):
    engine = _model_engine()
    portfolio = engine.portfolio()
    assert portfolio.source == "synthetic"
    assert portfolio.capital <= portfolio.budget * 1.001
    assert any(p.instrument != "free_sale" for p in portfolio.positions)
    first = portfolio.positions[0]
    assert engine.position(first.id).position.id == first.id
    assert engine.opportunities(Product.hotel).cells


def test_reports_serve_model_track_files(app):
    from app.reports import REPORTS

    assert TestClient(app).get("/api/models").status_code == 401
    if not (REPORTS / "index.json").exists():
        pytest.skip("no model reports in this checkout")
    viewer = sign_in(app, "viewer")
    lab = viewer.get("/api/models").json()
    assert lab["tasks"] and all(t["models"] for t in lab["tasks"])
    for task in lab["tasks"]:
        assert sum(m["chosen"] for m in task["models"]) == 1
    season = viewer.get("/api/replay").json()
    assert season["synthetic"] is True and len(season["weeks"]) > 1


def test_signup_creates_a_signed_in_account(app):
    client = TestClient(app)
    response = client.post("/api/signup", json={"name": "new tester", "password": PASSWORD, "role": "buyer"})
    assert response.status_code == 201
    assert response.json() == {"name": "new tester", "role": "buyer"}
    assert client.get("/api/me").json()["name"] == "new tester"


def test_signup_never_replaces_an_existing_user(app):
    client = TestClient(app)
    taken = client.post("/api/signup", json={"name": "approver", "password": "another-password-1", "role": "approver"})
    assert taken.status_code == 409
    assert sign_in(app, "approver").get("/api/me").status_code == 200  # old password still works


def test_signup_checks_password_length_and_can_be_turned_off(app, monkeypatch):
    client = TestClient(app)
    assert client.post("/api/signup", json={"name": "short", "password": "abc"}).status_code == 422
    monkeypatch.setenv("SIGNUP", "0")
    assert client.post("/api/signup", json={"name": "late", "password": PASSWORD}).status_code == 403
