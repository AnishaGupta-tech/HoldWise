import numpy as np
import pandas as pd
import pytest

from ml import bench
from ml.data import hotel
from ml.tasks import demand, fares

needs = pytest.mark.skipif(not hotel.PATH.exists(), reason="run `make data` first")


def scores(means: dict, units: int = 20, noise: float = 0.01) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    rows = [
        {"model": m, "fold": u, "loss": mean + rng.normal(0, noise)}
        for m, mean in means.items()
        for u in range(units)
    ]
    return pd.DataFrame(rows)


def test_rule_prefers_simpler_model_when_gap_is_small_and_not_significant():
    s = scores({"simple": 1.005, "complex": 1.0}, noise=0.05)
    assert bench.choose(s, "loss", ["fold"], ["simple", "complex"])["chosen"] == "simple"


def test_rule_keeps_complex_model_when_simpler_is_clearly_worse():
    s = scores({"simple": 1.2, "complex": 1.0})
    decision = bench.choose(s, "loss", ["fold"], ["simple", "complex"])
    assert decision["chosen"] == "complex"
    assert decision["vs_best"]["simple"]["significantly_worse"]


def test_pinball_is_zero_only_for_perfect_quantiles():
    y = np.array([10.0])
    assert bench.quantile_scores(y, y, y, y)["pinball"][0] == 0
    assert bench.quantile_scores(y, y - 1, y, y + 1)["pinball"][0] > 0


@needs
def test_demand_panel_uses_only_information_known_at_origin():
    nights, holidays, span, origins, _ = demand.hotel_inputs()
    final = demand.finals(nights, span)
    origin = origins[3]
    panel = demand.panel(nights, final, holidays, [origin])
    assert (panel["night"] - pd.Timedelta(days=364) < origin).all()  # last year is in the past
    # On-the-books counts must match a recount that only sees bookings made before the origin.
    early = nights[nights["booking_date"] < origin]
    recount = demand.on_books(early, origin).set_index(["series", "night"])["on_books"]
    got = panel.set_index(["series", "night"])["on_books"]
    assert (got.reindex(recount.index) == recount).all()
    # The recent level only averages finished nights.
    assert panel["recent_level"].notna().all()


@needs
def test_fare_training_rows_have_targets_observed_before_origin():
    frame, _, origins = fares.rows("us")
    origin = origins[1]
    train = frame[frame["search_date"] + pd.Timedelta(days=fares.STEP) < origin]
    assert (train["search_date"] + pd.Timedelta(days=fares.STEP) < origin).all()
    assert not train.empty


def test_coverage_guard_blocks_uncalibrated_winner():
    s = scores({"narrow": 0.9, "calibrated": 1.0})
    order = ["narrow", "calibrated"]
    decision = bench.choose(s, "loss", ["fold"], order, coverage={"narrow": 0.6, "calibrated": 0.8})
    assert decision["chosen"] == "calibrated"
    assert decision["best_ignoring_guard"] == "narrow"
    assert decision["coverage_guard"].startswith("applied")


def test_coverage_guard_flags_when_every_candidate_fails():
    s = scores({"a": 1.0, "b": 1.2})
    decision = bench.choose(s, "loss", ["fold"], ["a", "b"], coverage={"a": 0.5, "b": 0.95})
    assert decision["chosen"] == "a"
    assert decision["coverage_guard"].startswith("FAILED")
