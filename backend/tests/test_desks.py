"""The model-engine desks: stress, contract terms, negotiation, pricing, monitor, data hub.

The HTTP layer is checked against an engine that serves the committed fixtures, so these tests
run without the back-test output; the fixtures themselves are validated against the contract.
"""

import json
from pathlib import Path

import pytest
from app import models
from app.auth import Role
from app.main import create_app
from fastapi.testclient import TestClient

FIXTURES = Path(__file__).resolve().parents[2] / "contracts" / "fixtures"
PASSWORD = "correct-horse-battery"
STRESS = {
    "destination": "Dubai",
    "starts_on": "2026-06-22",
    "ends_on": "2026-06-28",
    "demand_shock": 0.6,
}


def fixture(name: str):
    path = FIXTURES / f"{name}.json"
    if not path.exists():
        pytest.skip("run `make contracts-live` to write the model-engine fixtures")
    return json.loads(path.read_text())


class FixtureEngine:
    """Answers from contracts/fixtures; records what it was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.lot = fixture("terms")["position_id"]

    def stress(self, request):
        self.calls.append(("stress", request))
        return models.StressResult.model_validate(fixture("stress"))

    def _lot(self, name, model, position_id):
        return model.model_validate(fixture(name)) if position_id == self.lot else None

    def term_value(self, position_id):
        return self._lot("terms", models.TermValue, position_id)

    def negotiation(self, position_id):
        return self._lot("negotiation", models.NegotiationBrief, position_id)

    def evaluate_offer(self, request):
        self.calls.append(("offer", request))
        return models.OfferEvaluation.model_validate(fixture("offer"))

    def pricing(self, position_id):
        return self._lot("pricing", models.Pricing, position_id)

    def monitor(self):
        return models.Monitor.model_validate(fixture("monitor"))

    def ingest(self, path, kind, dataset_id):
        self.calls.append(("ingest", Path(path).read_bytes(), kind, dataset_id))
        return models.Ingest.model_validate(fixture("ingest"))

    def datasets(self):
        return [models.Dataset.model_validate(d) for d in fixture("datasets")]

    def rebuild(self, dataset_id):
        self.calls.append(("rebuild", dataset_id))
        return models.Rebuild.model_validate(fixture("rebuild"))

    def upload_kinds(self):
        return ["bookings", "supplier_terms"]


def make(tmp_path, engine=None):
    app = create_app(
        engine,
        ledger_path=tmp_path / "ledger.sqlite",
        users_path=tmp_path / "users.sqlite",
        web_dir=tmp_path / "web",
    )
    for role in Role:
        app.state.users.save(role.value, role, PASSWORD)
    return app


def sign_in(app, name):
    client = TestClient(app)
    assert client.post("/api/login", json={"name": name, "password": PASSWORD}).status_code == 200
    return client


@pytest.fixture
def engine():
    return FixtureEngine()


@pytest.fixture
def app(tmp_path, engine):
    return make(tmp_path, engine)


@pytest.mark.parametrize(
    "name, model",
    [
        ("stress", models.StressResult),
        ("terms", models.TermValue),
        ("negotiation", models.NegotiationBrief),
        ("pricing", models.Pricing),
        ("offer", models.OfferEvaluation),
        ("offer_unclear", models.OfferEvaluation),
        ("monitor", models.Monitor),
        ("ingest", models.Ingest),
        ("ingest_rejected", models.Ingest),
        ("rebuild", models.Rebuild),
        ("allocation_model", models.Allocation),
        ("offers", models.OfferComparison),
        ("release_advice", models.ReleaseAdvice),
        ("direct_contracts", models.DirectCandidates),
        ("sensitivity", models.Sensitivity),
        ("explanation", models.Explanation),
        ("risk_events", models.RiskEvents),
        ("fare_outlook", models.FareOutlook),
        ("track_record", models.TrackRecord),
        ("replan", models.Replan),
        ("pledges", models.Pledges),
    ],
)
def test_fixtures_match_the_contract(name, model):
    model.model_validate(fixture(name))


def test_solved_allocation_reports_the_solver():
    solver = fixture("allocation_model")["solver"]
    assert {"status", "cut_short", "seconds"} <= solver.keys()


def test_rebuilt_data_is_labelled_uploaded():
    assert fixture("rebuild")["source"] == "uploaded"
    assert all(d["source"] == "uploaded" for d in fixture("datasets"))


def test_direct_contract_is_listed_but_not_modelled():
    options = fixture("terms")["options"]
    direct = [o for o in options if o["instrument"] == "direct_contract"]
    assert direct and not direct[0]["modelled"]
    assert sum(o.get("current_terms", False) for o in options) == 1


def test_desks_serve_the_engine(app, engine):
    viewer = sign_in(app, "viewer")
    lot = engine.lot
    for path in ("terms", "negotiation", "pricing"):
        assert viewer.get(f"/api/positions/{lot}/{path}").status_code == 200
        assert viewer.get(f"/api/positions/nope/{path}").status_code == 404
    assert viewer.get("/api/monitor").json()["counts"]
    body = viewer.get("/api/datasets").json()
    assert body["kinds"] == ["bookings", "supplier_terms"]


def test_stress_passes_the_event_and_checks_dates(app, engine):
    viewer = sign_in(app, "viewer")
    assert viewer.post("/api/stress", json=STRESS).status_code == 200
    _, request = engine.calls[-1]
    assert request.demand_shock == 0.6 and request.destination == "Dubai"
    backwards = {**STRESS, "ends_on": "2026-06-01"}
    assert viewer.post("/api/stress", json=backwards).status_code == 422
    assert viewer.post("/api/stress", json={**STRESS, "demand_shock": -0.1}).status_code == 422


def test_upload_needs_a_buyer_and_a_known_table(app, engine):
    files = {"file": ("bookings.csv", b"booking_id\n1\n", "text/csv")}
    viewer, buyer = sign_in(app, "viewer"), sign_in(app, "buyer")
    assert viewer.post("/api/datasets", files=files, data={"kind": "bookings"}).status_code == 403
    assert buyer.post("/api/datasets", files=files, data={"kind": "guests"}).status_code == 422
    bad_id = {"kind": "bookings", "dataset_id": "../x"}
    assert buyer.post("/api/datasets", files=files, data=bad_id).status_code == 422
    response = buyer.post("/api/datasets", files=files, data={"kind": "bookings"})
    assert response.status_code == 200
    assert engine.calls[-1] == ("ingest", b"booking_id\n1\n", "bookings", None)


def test_upload_over_50_mb_never_reaches_the_engine(app, engine, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10)
    buyer = sign_in(app, "buyer")
    files = {"file": ("bookings.csv", b"x" * 11, "text/csv")}
    assert buyer.post("/api/datasets", files=files, data={"kind": "bookings"}).status_code == 413
    assert not any(call[0] == "ingest" for call in engine.calls)


def test_rebuild_needs_an_approver_and_a_known_dataset(app, engine):
    known = fixture("datasets")[0]["dataset_id"]
    assert sign_in(app, "buyer").post(f"/api/datasets/{known}/rebuild").status_code == 403
    approver = sign_in(app, "approver")
    assert approver.post("/api/datasets/missing/rebuild").status_code == 404
    assert approver.post(f"/api/datasets/{known}/rebuild").json()["switched"] is True
    assert engine.calls[-1] == ("rebuild", known)


def test_sample_engine_says_the_desks_need_the_model_engine(tmp_path):
    viewer = sign_in(make(tmp_path), "viewer")
    response = viewer.get("/api/monitor")
    assert response.status_code == 503 and "ENGINE=model" in response.json()["detail"]
    assert viewer.post("/api/stress", json=STRESS).status_code == 503
    assert viewer.post("/api/offers/evaluate", json=OFFER).status_code == 503


def test_report_notes_are_served_by_name_only(app):
    viewer = sign_in(app, "viewer")
    note = viewer.get("/api/reports/synthetic_assumptions.md")
    assert note.status_code == 200 and note.text
    assert viewer.get("/api/reports/..%2Fpyproject.toml").status_code == 404
    assert viewer.get("/api/reports/missing.md").status_code == 404


OFFER = {
    "week_start": "2026-06-22",
    "instrument": "releasable_allotment",
    "qty_per_night": 12,
    "unit_cost": 5200,
    "destination": "Dubai",
    "product_type": "hotel",
}


def test_offer_is_scored_and_checked(app, engine):
    viewer = sign_in(app, "viewer")
    body = viewer.post("/api/offers/evaluate", json=OFFER).json()
    assert (
        body["verdict"] in ("take", "decline") and body["plan_impact"]["within_budget"] is not None
    )
    _, request = engine.calls[-1]
    assert request.qty_per_night == 12 and request.destination == "Dubai"
    for bad in (
        {"qty_per_night": 0},
        {"unit_cost": -1},
        {"instrument": "free_sale_x"},
        {"pay_share_upfront": 1.5},
    ):
        assert viewer.post("/api/offers/evaluate", json={**OFFER, **bad}).status_code == 422


def test_unclear_offer_lists_the_choices():
    unclear = fixture("offer_unclear")
    assert unclear["error"] and unclear["verdict"] is None
    assert unclear["product_keys"] or unclear["weeks"] or unclear["instruments"]


NEW_READS = {
    "direct-contracts": ("direct_contract_candidates", "direct_contracts", models.DirectCandidates),
    "risk-events": ("risk_events", "risk_events", models.RiskEvents),
    "track-record": ("track_record", "track_record", models.TrackRecord),
    "replan": ("replan", "replan", models.Replan),
    "pledges": ("pledges", "pledges", models.Pledges),
}


@pytest.mark.parametrize("path", NEW_READS)
def test_new_reads_serve_the_engine(app, engine, path):
    method, name, model = NEW_READS[path]
    setattr(engine, method, lambda: model.model_validate(fixture(name)))
    assert sign_in(app, "viewer").get(f"/api/{path}").status_code == 200


def test_offer_comparison_takes_one_to_twelve(app, engine):
    engine.evaluate_offers = lambda offers: models.OfferComparison.model_validate(fixture("offers"))
    viewer = sign_in(app, "viewer")
    assert viewer.post("/api/offers/compare", json={"offers": [OFFER]}).status_code == 200
    for count in (0, 13):
        body = {"offers": [OFFER] * count}
        assert viewer.post("/api/offers/compare", json=body).status_code == 422


def test_only_tables_that_are_used_can_be_uploaded():
    from app.engine import ModelEngine

    kinds = ModelEngine.upload_kinds(None)
    assert kinds == ["bookings", "inventory_snapshots", "supplier_terms"]


def test_only_rupee_files_are_accepted(tmp_path):
    from app.engine import ModelEngine

    path = tmp_path / "bookings.csv"
    path.write_text("booking_id,currency\n1,EUR\n")
    result = ModelEngine.ingest(None, str(path), "bookings", None)
    assert not result.accepted and "EUR" in result.errors[0]
