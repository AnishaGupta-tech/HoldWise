import json

import numpy as np
import pandas as pd
import pytest

from engine import service

pytestmark = pytest.mark.skipif(
    not service.PLAN.exists() or not service.REPORT.exists(),
    reason="run `uv run python -m engine.backtest` first",
)


@pytest.fixture(scope="module")
def engine():
    return service.ModelEngine()


@pytest.fixture(scope="module")
def lot(engine):
    return engine.portfolio()["positions"][0]["id"]


def strip(value):
    """Drop timing fields, which vary between runs."""
    if isinstance(value, dict):
        return {k: strip(v) for k, v in value.items() if k not in ("seconds",)}
    if isinstance(value, list):
        return [strip(v) for v in value]
    return value


def first_destination(engine):
    position = engine.portfolio()["positions"][0]
    return position["destination"], position["travel_start"], position["travel_end"]


def test_allocate_respects_budget_and_reports_solver_status(engine):
    budget = engine.portfolio()["budget"] * 0.5
    result = engine.allocate(budget)
    assert result["capital"] <= budget + 1e-6
    assert {"status", "cut_short", "seconds"} <= set(result["solver"])
    json.dumps(result)


def test_stress_zero_shock_never_raises_expected_profit(engine):
    destination, start, end = first_destination(engine)
    result = engine.stress(destination, start, end, 0.0)
    before, after = result["portfolio_before"], result["portfolio_after"]
    assert after["expected_profit"] <= before["expected_profit"] + 1e-6
    for p in result["positions"]:
        assert p["expected_profit_after"] <= p["expected_profit_before"] + 1e-6
        assert p["recommended_action"] in ("release", "hold", "resell")
    json.dumps(result)


def test_stress_unit_shock_changes_nothing(engine):
    destination, start, end = first_destination(engine)
    result = engine.stress(destination, start, end, 1.0)
    assert result["portfolio_after"] == result["portfolio_before"]
    assert result["cvar95_change"] == 0
    assert all(p["recommended_action"] == "hold" for p in result["positions"])


def test_stress_is_deterministic(engine):
    destination, start, end = first_destination(engine)
    first = engine.stress(destination, start, end, 0.6)
    assert strip(first) == strip(engine.stress(destination, start, end, 0.6))


def test_term_value_lists_options_and_values_them_against_the_choice(engine, lot):
    result = engine.term_value(lot)
    modelled = [o for o in result["options"] if o["modelled"]]
    assert any(o["instrument"] == "free_sale" for o in modelled)
    assert any(not o["modelled"] for o in result["options"])  # direct contract listed
    current = [o for o in modelled if o["current_terms"]]
    assert len(current) == 1 and current[0]["value_vs_chosen"] == 0
    assert result["assumptions"].endswith("synthetic_assumptions.md")
    assert strip(result) == strip(engine.term_value(lot))


def test_evaluate_offer_matches_term_value_and_walk_away_breaks_even(engine, lot):
    values = engine.term_value(lot)
    current = next(o for o in values["options"] if o.get("current_terms"))
    key = engine.ctx()["lots"].table.set_index("lot_id").loc[lot, "product_key"]
    args = (values["week_start"], current["instrument"], values["qty_per_night"])
    kw = {"product_key": key, "price_multiplier": values["price_multiplier"]}
    offer = engine.evaluate_offer(*args, current["unit_cost"], **kw)
    for field in ("expected_profit", "profit_p50", "prob_loss", "cvar95_loss"):
        assert offer[field] == current[field]
    assert offer["plan_impact"]["cvar95_change"] == 0  # same contract: plan unchanged
    at_walk_away = engine.evaluate_offer(*args, offer["walk_away_unit_cost"], **kw)
    assert abs(at_walk_away["value_vs_free_sale"]) < 0.01 * abs(offer["value_vs_free_sale"])
    json.dumps(offer)


def test_evaluate_offer_rejects_bad_input(engine, lot):
    key = engine.ctx()["lots"].table.set_index("lot_id").loc[lot, "product_key"]
    week = engine.term_value(lot)["week_start"]
    instrument = engine.evaluate_offer(week, "air_series", 1, 1.0, product_key=key)
    other = "guaranteed_block" if instrument.get("product") == "air" else "air_series"
    assert "error" in engine.evaluate_offer(week, "air_series", 0, 100.0, product_key=key)
    assert "error" in engine.evaluate_offer("1990-01-01", "air_series", 5, 100.0, product_key=key)
    assert "error" in engine.evaluate_offer(week, other, 5, 100.0, product_key=key)


def test_negotiation_prices_are_ordered_and_text_is_plain(engine, lot):
    brief = engine.negotiation(lot)
    assert brief["target_price"] <= brief["walk_away_price"]
    assert brief["current_price"] <= brief["walk_away_price"]  # held positions earn money
    text = json.dumps(brief)
    assert "**" not in text and "`" not in text
    assert brief["ask"] and brief["risks"]


def test_pricing_grid_and_synthetic_flag(engine, lot):
    result = engine.pricing(lot)
    assert result["synthetic"] is True
    low, high = result["elasticity"]["ci95"]
    assert low <= result["elasticity"]["estimate"] <= high
    for row in result["grid"]:
        assert row["profit_p10"] <= row["profit_p90"]
    assert result["recommended"] in result["grid"]


def test_monitor_status_follows_the_band(engine):
    result = engine.monitor()
    for p in result["positions"]:
        band = p["expected_to_date"]
        if p["status"] == "behind":
            assert p["booked_to_date"] < band["p10"]
        elif p["status"] == "ahead":
            assert p["booked_to_date"] > band["p90"]
        if p["release_decision_due"]:
            assert 0 <= p["days_to_release"] <= service.RELEASE_DUE_DAYS
    assert sum(result["counts"].values()) == len(result["positions"])


def test_pace_has_booked_values_up_to_planning_date(engine, lot):
    pace = engine.position(lot)["pace"]
    booked = [p for p in pace if p["booked"] is not None]
    forecast = [p for p in pace if p["forecast"] is not None]
    assert booked and forecast
    assert min(p["days_before"] for p in booked) == max(p["days_before"] for p in forecast)


def test_replay_and_models_shapes(engine):
    replay = engine.replay()
    assert replay["source"] == "synthetic" and replay["weeks"]
    assert "milp_cvar" in replay["weeks"][0]["policies"]
    models = engine.models()
    assert models["tasks"] and {"champion", "models", "source"} <= set(models["tasks"][0])


def test_ingest_rejects_unknown_columns_large_files_and_other_types(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "UPLOADS", tmp_path / "uploads")
    bad = tmp_path / "bad.csv"
    pd.DataFrame({"booking_id": ["1"], "surprise": [1]}).to_csv(bad, index=False)
    result = engine.ingest(str(bad), "bookings")
    assert not result["accepted"] and "unknown columns" in result["errors"][0]
    script = tmp_path / "evil.py"
    script.write_text("raise SystemExit")
    assert not engine.ingest(str(script), "bookings")["accepted"]
    monkeypatch.setattr(service, "MAX_UPLOAD_BYTES", 10)
    assert "larger than 50 MB" in engine.ingest(str(bad), "bookings")["errors"][0]


def test_ingest_reports_row_errors(engine, tmp_path, monkeypatch):
    from ml.data import hotel

    monkeypatch.setattr(service, "UPLOADS", tmp_path / "uploads")
    bookings = hotel.to_bookings(hotel.load().head(50))
    bookings.loc[bookings.index[3], "product_type"] = "car"
    path = tmp_path / "bookings.parquet"
    bookings.to_parquet(path)
    result = engine.ingest(str(path), "bookings")
    assert not result["accepted"]
    assert any(e["row"] == 4 and e["column"] == "product_type" for e in result["row_errors"])


def test_rebuild_switches_to_uploaded_data(tmp_path, monkeypatch):
    from ml.data import hotel

    monkeypatch.setattr(service, "UPLOADS", tmp_path / "uploads")
    engine = service.ModelEngine()
    frame = hotel.load()
    bookings = hotel.to_bookings(frame[frame["hotel"] == "Resort Hotel"])
    path = tmp_path / "bookings.parquet"
    bookings.to_parquet(path)
    ingested = engine.ingest(str(path), "bookings", dataset_id="resort")
    assert ingested["accepted"]
    assert engine.datasets()[0]["dataset_id"] == "resort"
    result = engine.rebuild("resort")
    assert result["switched"] and engine.portfolio()["source"] == "uploaded"
    assert result["verdict"] == "cannot recommend"  # no supplier terms uploaded


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    """An engine rebuilt on the Resort Hotel bookings and the demo supplier terms."""
    from ml.data import hotel
    from scripts import demo_upload

    folder = tmp_path_factory.mktemp("demo")
    saved, service.UPLOADS = service.UPLOADS, folder / "uploads"
    engine = service.ModelEngine()
    frame = hotel.load()
    bookings = hotel.to_bookings(frame[frame["hotel"] == "Resort Hotel"])
    bookings.to_parquet(folder / "bookings.parquet")
    assert engine.ingest(str(folder / "bookings.parquet"), "bookings", "demo")["accepted"]
    assert engine.ingest(str(demo_upload.TERMS), "supplier_terms", "demo")["accepted"]
    engine.rebuild_result = engine.rebuild("demo")
    yield engine
    service.UPLOADS = saved


def test_rebuild_with_demo_supplier_terms_buys_contracts(demo):
    result = demo.rebuild_result
    assert result["verdict"] == "ready" and result["positions"] > 0
    lots = demo.ctx()["lots"].table
    assert lots["lot_id"].is_unique  # one lot per product and week, room types not merged


def test_uploaded_monitor_explains_an_empty_book(demo, engine):
    assert demo.monitor()["note"].startswith("No booking in the data is for any planned week")
    assert engine.monitor()["note"] is None  # synthetic bookings run ahead of the as-of date


def test_positions_carry_product_key_and_week(engine, demo):
    for e in (engine, demo):
        position = e.portfolio()["positions"][0]
        assert position["product_key"] and position["week_start"] == position["travel_start"]
        offer = e.evaluate_offer(
            position["week_start"],
            position["instrument"],
            1,
            1.0,
            product_key=position["product_key"],
        )
        assert offer["position_id"] == position["id"]


def test_offer_target_cost_matches_negotiation_and_is_below_walk_away(engine, lot):
    values = engine.term_value(lot)
    current = next(o for o in values["options"] if o.get("current_terms"))
    key = engine.ctx()["lots"].table.set_index("lot_id").loc[lot, "product_key"]
    offer = engine.evaluate_offer(
        values["week_start"],
        current["instrument"],
        values["qty_per_night"],
        current["unit_cost"],
        product_key=key,
        price_multiplier=values["price_multiplier"],
    )
    brief = engine.negotiation(lot)
    assert offer["target_unit_cost"] <= offer["walk_away_unit_cost"]
    assert offer["target_unit_cost"] == brief["target_price"]
    assert offer["walk_away_unit_cost"] == brief["walk_away_price"]


def test_uploaded_pricing_refuses_a_non_negative_elasticity(demo):
    for position in demo.portfolio()["positions"]:
        result = demo.pricing(position["id"])
        if "error" in result and "elasticity" in result:
            assert (
                result["elasticity"]["ci95"][1] >= 0 and "not reliably negative" in result["error"]
            )
        elif "grid" in result:
            assert result["elasticity"]["ci95"][1] < 0


def test_evaluate_offers_picks_a_cheaper_copy_of_a_held_contract_once(engine, lot):
    position = next(p for p in engine.portfolio()["positions"] if p["id"] == lot)
    values = engine.term_value(lot)
    base = {
        "week_start": position["week_start"],
        "instrument": position["instrument"],
        "qty_per_night": values["qty_per_night"],
        "product_key": position["product_key"],
        "price_multiplier": values["price_multiplier"],
    }
    cheap = {**base, "unit_cost": position["unit_cost"] * 0.8}
    dear = {**base, "unit_cost": position["unit_cost"] * 0.9}
    result = engine.evaluate_offers([dear, cheap])
    assert result["chosen"] == [1]  # same lot: only one, the cheaper
    assert result["after"]["expected_profit"] > result["before"]["expected_profit"]
    assert result["after"]["capital"] <= result["budget"] + 1e-6
    assert "error" in engine.evaluate_offers([])
    json.dumps(result)


def test_release_advice_releases_when_nothing_is_booked(engine, monkeypatch):
    ctx = engine.ctx()
    held = [ctx["cands"].loc[j] for j in engine._held()]
    row = next(r for r in held if r["option"] == "air_series")
    normal = engine.release_advice(row["lot_id"])
    assert normal["expected_profit_recommended"] >= normal["expected_profit_hold"]
    monkeypatch.setattr(service, "_on_books", lambda nights, when: 0)
    empty = engine.release_advice(row["lot_id"])
    assert empty["action"] == "release" and empty["can_release"]
    assert empty["release_units"] > 0 and empty["expected_profit_change"] > 0
    assert "error" in engine.release_advice("nope")
    json.dumps(empty)


def test_direct_contract_pays_the_minimum_take_when_nothing_sells():
    import numpy as np

    from engine import plan
    from ml import synth

    zero = np.zeros((3, 7))
    price = np.full(7, 100.0)
    out = plan.lot_profit(
        zero,
        price,
        10,
        -1.0,
        "direct_contract",
        10,
        1.0,
        50.0,
        None,
        np.random.default_rng(0),
    )
    paid = np.ceil(synth.DIRECT_CONTRACT["min_take_share"] * 10) * 7
    assert np.allclose(out["profit"], -50.0 * paid) and np.allclose(out["held"], paid)


def test_direct_contracts_are_scored_and_listed(engine):
    positions = engine.portfolio()["positions"]
    hotel = next(p for p in positions if p["product"] == "hotel")
    air = next(p for p in positions if p["product"] == "air")
    direct = next(
        o for o in engine.term_value(hotel["id"])["options"] if o["instrument"] == "direct_contract"
    )
    assert direct["modelled"] and direct["min_take_share"] > 0
    assert not next(
        o for o in engine.term_value(air["id"])["options"] if o["instrument"] == "direct_contract"
    )["modelled"]
    result = engine.direct_contract_candidates()
    gains = [c["gain"] for c in result["candidates"]]
    assert gains == sorted(gains, reverse=True) and all(g > 0 for g in gains)
    for c in result["candidates"]:
        assert c["break_even_unit_cost"] > c["direct_unit_cost"]
    json.dumps(result)


def test_sensitivity_baseline_is_the_plan_and_costs_move_profit_the_right_way(engine, lot):
    result = engine.sensitivity()
    base = result["rows"][0]
    assert base["label"] == "baseline"
    assert abs(base["expected_profit"] - engine.unit["planned_expected_profit"]) < 1.0
    by = {(r["parameter"], r["change"]): r["expected_profit"] for r in result["rows"]}
    assert by[("unit_cost", 0.1)] < base["expected_profit"] < by[("unit_cost", -0.1)]
    assert by[("free_sale_cost_share", -0.1)] < base["expected_profit"]
    one = engine.sensitivity(lot, {"unit_cost": [0.05]})
    assert (
        one["positions"] == 1
        and one["rows"][1]["expected_profit"] < one["rows"][0]["expected_profit"]
    )
    assert "error" in engine.sensitivity(changes={"weather": [0.1]})
    json.dumps(result)


def test_track_record_is_labelled_and_compares_plans_with_outcomes(engine):
    result = engine.track_record()
    if "error" in result:
        pytest.skip(result["error"])
    assert result["source"] == "reports"
    forecasts = result["forecasts"]
    assert forecasts["label"] == "SYNTHETIC"
    for row in forecasts["by_destination"]:
        assert 0 <= row["coverage_p10_p90"] <= 1 and row["wape"] >= 0
    real = result["profits"]["real_hotels"]
    assert real["label"].startswith("REAL DATA")
    assert len({p["origin"] for p in real["plans"]}) == len(real["plans"])  # one row per plan


def test_explain_contributions_add_up_to_the_models_forecast(engine, demo, lot):
    from ml.tasks import demand

    for e, position_id in ((engine, lot), (demo, demo.portfolio()["positions"][0]["id"])):
        result = e.explain(position_id)
        model, test = e._explainer()
        week = pd.Timestamp(result["week_start"])
        rows = test[
            (test["series"].astype(str) == result["series"])
            & (test["night"] >= week)
            & (test["night"] < week + pd.Timedelta(days=7))
        ]
        predicted = float(model.predict(rows[demand.FEATURES]).sum())
        assert abs(result["series_forecast_p50"] - predicted) < 0.5
        assert {d["driver"] for d in result["drivers"]} == set(service.EXPLAIN_GROUPS)
        assert "**" not in json.dumps(result["text"])
    assert "error" in engine.explain("nope")


def test_risk_events_are_past_known_and_usable_as_stress_presets(engine, demo):
    result = engine.risk_events()
    assert result["events"] and result["synthetic"]
    for e in result["events"]:
        assert e["ends_on"] < result["as_of"]
        assert e["demand_ratio"] > 0 and e["preset"]["demand_shock"] >= 0
    preset = next(e for e in result["events"] if e["kind"] == "disruption")["preset"]
    _, start, end = first_destination(engine)
    shocked = engine.stress(preset["destination"], start, end, preset["demand_shock"])
    assert shocked["event"]["demand_shock"] == preset["demand_shock"]
    assert demo.risk_events()["events"] == [] and demo.risk_events()["note"]


def test_fare_outlook_bands_are_ordered_and_labelled(engine):
    from ml.data import aviation

    try:
        aviation.load_us_daily_min()
    except FileNotFoundError:
        pytest.skip("US fares not downloaded")
    result = engine.fare_outlook("DFW-ORD")
    assert result["source"] == "real data" and "not TBO" in result["data"]
    assert result["currency"] == "USD" and result["departures"]
    for d in result["departures"]:
        assert 0 <= d["p10"] <= d["p50"] <= d["p90"]
        assert d["departure_date"] > result["as_of"]
    assert "routes" in engine.fare_outlook("NOWHERE")
    json.dumps(result)


def test_replan_report_compares_both_policies_on_the_same_plans(engine):
    result = engine.replan()
    if "error" in result:
        pytest.skip(result["error"])
    low, high = result["gain_ci95"]
    assert low <= result["mean_gain_true_expected_profit"] <= high
    for unit in result["units"]:
        kept, topped = unit["milp_cvar"], unit["milp_cvar_weekly_topup"]
        assert topped["capital"] >= kept["capital"]
        assert unit["top_ups"] == len(unit["log"])
    weeks = engine.replay()["weeks"]
    assert any("milp_cvar_weekly_topup" in w["policies"] for w in weeks)


def test_pledge_study_reports_both_scopes_with_intervals(engine):
    result = engine.pledges()
    if "error" in result:
        pytest.skip(result["error"])
    assert result["label"] == "SYNTHETIC" and len(result["results"]) == 2
    for row in result["results"]:
        low, high = row["difference_ci95"]
        assert row["significant"] == (high < 0 or low > 0)


def test_pledge_signal_uses_only_pledges_made_before_the_origin():
    from ml import pledges

    panel = pd.DataFrame(
        {
            "series": pd.Categorical(["s", "s"]),
            "night": pd.to_datetime(["2026-03-01", "2026-03-01"]),
            "origin": pd.to_datetime(["2026-01-01", "2026-01-10"]),
        }
    )
    pledged = pd.DataFrame(
        {
            "series": ["s", "s"],
            "night": pd.to_datetime(["2025-12-01", "2026-03-01"]),
            "pledged": [10, 20],
            "asked": [7, 0],
            "pledged_at": pd.to_datetime(["2025-10-06", "2026-01-04"]),
        }
    )
    out, _ = pledges.add_signal(panel, pledged)
    assert np.isnan(out.loc[0, pledges.FEATURE])  # pledge made after this origin: unknown
    assert out.loc[1, pledges.FEATURE] == 20 * 0.7  # known, times the rate from finished nights


def test_fare_outlook_says_so_when_the_data_is_absent(engine, monkeypatch, tmp_path):
    from ml.data import aviation

    monkeypatch.setattr(aviation, "US_FARES", tmp_path / "missing.parquet")
    result = engine.fare_outlook("DFW-ORD")
    assert "not on this server" in result["error"] and result["routes"] == []


def test_concurrent_first_requests_build_the_planning_inputs_once(engine, monkeypatch):
    """On a 1 GB host, parallel builds ran out of memory (Railway 502s on 22 Dec)."""
    import threading
    import time

    real = service._planning_inputs()
    calls = []

    def slow_build(seed, origin):
        calls.append(1)
        time.sleep(0.3)
        return real

    service._planning_inputs.cache_clear()
    monkeypatch.setattr(service.backtest, "plan_inputs", slow_build)
    threads = [threading.Thread(target=service._planning_inputs) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1 and service._planning_inputs() is real


def test_release_share_from_memory_matches_the_planner():
    from engine import plan

    for product_type in ("hotel", "air"):
        for days in (7, 21, 30, 60):
            assert service._release_share(product_type, days) == plan.release_share(
                service.SEED, service.ORIGIN, product_type, days
            )
