import numpy as np
import pandas as pd
import pytest

from engine import plan

PRICE = np.full(7, 100.0)


def profit(demand, option="guaranteed_block", qty=10, multiplier=1.0, cost=70.0, share=None):
    return plan.lot_profit(
        np.asarray(demand, float),
        PRICE,
        20,
        -1.0,
        option,
        qty,
        multiplier,
        cost,
        share,
        np.random.default_rng(0),
    )


def test_free_sale_at_list_price_is_zero_incremental():
    out = profit(np.full((5, 7), 15), option="free_sale", qty=0)
    assert np.allclose(out["profit"], 0)


def test_block_gains_when_demand_exceeds_free_sale_capacity_and_loses_when_unsold():
    busy = profit(np.full((1, 7), 40))["profit"][0]  # 10 extra units sold per night
    assert busy == pytest.approx(7 * 10 * (100 - 70))
    empty = profit(np.zeros((1, 7)))["profit"][0]  # nothing sold, block fully paid
    assert empty == pytest.approx(-7 * 10 * 70)


def test_release_never_keeps_more_than_bought():
    out = profit(np.full((50, 7), 3), option="releasable_allotment", qty=10, share=0.6)
    assert (out["held"] <= 70).all() and (out["held"] < 70).any()


def test_optimiser_respects_budget_one_per_lot_and_risk_limit():
    rng = np.random.default_rng(1)
    rows, profits = [], []
    for lot in range(6):
        for option in range(3):
            capital = 10.0 * (option + 1)
            draws = rng.normal(5 * (option + 1), 4 * (option + 1) ** 2, 200)
            rows.append({"lot": lot, "capital": capital})
            profits.append(draws)
    cands, profits = pd.DataFrame(rows), np.array(profits)
    budget, limit = 80.0, 5.0
    chosen = plan.optimise(cands, profits, budget, limit, time_limit=30)
    assert cands.loc[chosen, "capital"].sum() <= budget + 1e-6
    assert cands.loc[chosen, "lot"].is_unique
    assert plan.cvar_loss(profits[chosen].sum(axis=0)) <= limit + 1e-6
    unlimited = plan.optimise(cands, profits, budget, None, time_limit=30)
    assert profits[unlimited].sum(axis=0).mean() >= profits[chosen].sum(axis=0).mean() - 1e-6


def test_service_responses_have_contract_fields():
    from engine import service

    if not service.PLAN.exists():
        pytest.skip("run `uv run python -m engine.backtest` first")
    engine = service.ModelEngine()
    portfolio = engine.portfolio()
    assert portfolio["source"] == "synthetic"
    assert portfolio["capital"] <= portfolio["budget"] + 1e-6
    position = portfolio["positions"][0]
    assert set(position) == {
        "id",
        "product",
        "product_key",
        "week_start",
        "destination",
        "name",
        "travel_start",
        "travel_end",
        "verdict",
        "instrument",
        "units",
        "unit_cost",
        "sell_price",
        "capital",
        "incremental_profit",
        "downside",
        "demand",
        "release_by",
        "reasons",
        "missing_data",
    }
    demand = position["demand"]
    assert demand["p10"] <= demand["p50"] <= demand["p90"]
    detail = engine.position(position["id"])
    assert detail["pace"] and engine.position("nope") is None
    assert engine.opportunities("hotel")["cells"]


def test_releasable_contract_not_offered_after_its_release_date():
    origin = pd.Timestamp("2026-05-04")
    assert not plan.contract_possible("air_series", pd.Timestamp("2026-06-01"), origin)
    assert plan.contract_possible("air_series", pd.Timestamp("2026-06-08"), origin)
    assert plan.contract_possible("guaranteed_block", pd.Timestamp("2026-05-05"), origin)


def test_no_position_has_release_date_before_planning_date():
    from engine import service

    if not service.PLAN.exists():
        pytest.skip("run `uv run python -m engine.backtest` first")
    engine = service.ModelEngine()
    as_of = engine.portfolio()["as_of"]
    for position in engine.portfolio()["positions"]:
        assert position["release_by"] is None or position["release_by"] > as_of
