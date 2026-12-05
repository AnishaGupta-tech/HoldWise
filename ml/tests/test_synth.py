import pandas as pd
import pytest

from ml import synth

needs = pytest.mark.skipif(not synth.EDA.exists(), reason="run `uv run python -m ml.eda` first")


@pytest.fixture(scope="module")
def world():
    return synth.generate(seed=1)


@needs
def test_same_seed_gives_same_world(world):
    again = synth.generate(seed=1)
    pd.testing.assert_frame_equal(world["truth"], again["truth"])


@needs
def test_sales_respect_demand_and_capacity(world):
    truth = world["truth"]
    assert (truth["sold"] <= truth["true_demand"]).all()
    assert (truth["sold"] <= truth["capacity"]).all()
    assert truth["sold_out"].any() and not truth["sold_out"].all()


@needs
def test_known_at_precedes_travel_and_outcomes_follow_booking(world):
    bookings = world["bookings"]
    travel = bookings["travel_date"].dt.tz_localize("UTC")
    assert (bookings["booked_at"] <= travel + pd.Timedelta(days=1)).all()
    cancelled = bookings.dropna(subset=["cancelled_at"])
    assert (cancelled["cancelled_at"] >= cancelled["booked_at"]).all()
    snaps = world["inventory_snapshots"]
    assert (snaps["observed_at"].dt.tz_localize(None) <= snaps["travel_date"]).all()


@needs
def test_refused_searches_are_exactly_the_lost_demand(world):
    truth, searches = world["truth"], world["searches"]
    assert (~searches["available"]).sum() == (truth["true_demand"] - truth["sold"]).sum()
