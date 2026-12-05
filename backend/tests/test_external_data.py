from pathlib import Path

import duckdb
import pytest

RAW = Path(__file__).resolve().parents[2] / "data" / "raw"


def count(relation: str) -> int:
    return duckdb.sql(f"select count(*) from {relation}").fetchall()[0][0]


@pytest.mark.parametrize(
    ("path", "rows"),
    [
        ("us_fares_2026/flight_prices.parquet", 38_584_829),
        ("freshretail/train.parquet", 4_500_000),
        ("freshretail/eval.parquet", 350_000),
        ("airbnb_bangkok/calendar.csv.gz", 11_286_530),
        ("airbnb_singapore/calendar.csv.gz", 1_170_950),
        ("airbnb_istanbul/calendar.csv.gz", 9_939_684),
    ],
)
def test_downloaded_row_counts(path, rows):
    target = RAW / path
    if not target.exists():
        pytest.skip("run `make data` first")
    assert count(f"'{target}'") == rows
