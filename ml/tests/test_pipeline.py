import json

import numpy as np
import pandas as pd
import pytest

from ml import bench, pipeline


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "CHAMPIONS", tmp_path / "champions")
    monkeypatch.setattr(pipeline, "LEADERBOARD", tmp_path / "leaderboard.json")
    return tmp_path


def scores(means: dict, units: int = 20, noise: float = 0.01, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame(
        [
            {"model": m, "fold": u, "loss": mu + rng.normal(0, noise)}
            for m, mu in means.items()
            for u in range(units)
        ]
    )


def select(frame, order, fp="abc"):
    return pipeline.select("demand", "test", frame, "loss", ["fold"], order, fp, True, "loss")


def test_champion_kept_unless_challenger_is_significantly_better(store):
    order = ["simple", "complex"]
    first = select(scores({"simple": 1.0, "complex": 1.3}), order)
    assert first["champion"] == "simple"
    # Complex now slightly better but within noise and the 2% margin: rule keeps simple anyway.
    close = select(scores({"simple": 1.0, "complex": 0.995}, noise=0.05), order)
    assert close["champion"] == "simple"
    # Complex clearly and significantly better: promoted.
    clear = select(scores({"simple": 1.0, "complex": 0.7}), order)
    assert clear["champion"] == "complex"
    assert "significantly" in clear["promotion"]


def test_challenger_not_significantly_better_is_not_promoted(store):
    per_unit = pd.DataFrame(
        {"champ": np.full(20, 1.0), "new": 1.0 + np.random.default_rng(1).normal(0, 0.05, 20)}
    )
    promoted, why = pipeline.promote(per_unit, "champ", "new")
    assert not promoted and "champion kept" in why


def test_leaderboard_is_reproducible_with_same_data_and_seed(store):
    frame = scores({"a": 1.0, "b": 1.1})
    select(frame, ["a", "b"])
    first = (store / "leaderboard.json").read_text()
    (store / "champions" / "demand__test.json").unlink()
    select(frame, ["a", "b"])
    assert (store / "leaderboard.json").read_text() == first
    entry = json.loads(first)["entries"]["demand@test"]
    assert {"models", "champion", "data_fingerprint", "libraries", "seed"} <= set(entry)


def test_fingerprint_changes_with_data():
    a = pd.DataFrame({"x": [1, 2]})
    assert pipeline.fingerprint(a) == pipeline.fingerprint(a.copy())
    assert pipeline.fingerprint(a) != pipeline.fingerprint(a.assign(x=[1, 3]))


def test_choice_reproducible_with_same_seed():
    frame = scores({"a": 1.0, "b": 1.01}, noise=0.05)
    assert bench.choose(frame, "loss", ["fold"], ["a", "b"]) == bench.choose(
        frame, "loss", ["fold"], ["a", "b"]
    )
