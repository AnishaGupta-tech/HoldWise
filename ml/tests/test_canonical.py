import pandas as pd
import pandera.errors
import pytest

from ml.data import canonical

TABLES = {"searches", "bookings", "inventory_snapshots", "supplier_terms", "events"}


def booking(**overrides):
    row = {
        "booking_id": "b1",
        "booked_at": "2026-01-10T08:00:00Z",
        "agency_id": "a1",
        "supplier_id": "s1",
        "product_type": "hotel",
        "product_key": "h1:DBL",
        "destination": "DXB",
        "travel_date": "2026-03-01",
        "units": 1,
        "sell_price": 250.0,
        "currency": "USD",
        "status": "confirmed",
    }
    return pd.DataFrame([row | overrides])


def test_contract_defines_the_five_tables_each_with_one_known_at():
    assert set(canonical.tables()) == TABLES
    for table, fields in canonical.tables().items():
        assert [f.role for f in fields].count("known_at") == 1, table
        assert canonical.schema(table) is not None


def test_valid_booking_passes_and_types_are_coerced():
    out = canonical.validate("bookings", booking())
    assert str(out["booked_at"].dtype) == "datetime64[ns, UTC]"
    assert str(out["units"].dtype) == "Int64"


@pytest.mark.parametrize(
    "bad",
    [
        {"product_type": "car"},  # not in enum
        {"status": "pending"},  # not in enum
        {"agency_id": None},  # required column is null
        {"surprise": 1},  # column not in contract
    ],
)
def test_invalid_booking_fails(bad):
    with pytest.raises(pandera.errors.SchemaErrors):
        canonical.validate("bookings", booking(**bad))


def test_missing_required_column_fails():
    with pytest.raises(pandera.errors.SchemaErrors):
        canonical.validate("bookings", booking().drop(columns="sell_price"))


def test_outcome_columns_are_never_features():
    for table, fields in canonical.tables().items():
        outcomes = {f.name for f in fields if f.role == "outcome"}
        assert not outcomes & set(canonical.columns_with_role(table, "feature")), table
    assert set(canonical.columns_with_role("bookings", "outcome")) == {"status", "cancelled_at"}


def test_as_of_drops_future_rows_and_outcomes():
    frame = canonical.validate(
        "bookings",
        pd.concat([booking(), booking(booking_id="b2", booked_at="2026-02-01T00:00:00Z")]),
    )
    inputs = canonical.as_of("bookings", frame, pd.Timestamp("2026-01-15", tz="UTC"))
    assert inputs["booking_id"].tolist() == ["b1"]
    assert "status" not in inputs.columns


def test_bad_role_in_contract_is_rejected(tmp_path):
    path = tmp_path / "schema.md"
    path.write_text(
        f"## t\n\n{canonical.HEADER}\n|---|---|---|---|---|\n| x | int | yes | label | m |\n"
    )
    with pytest.raises(ValueError, match="bad role"):
        canonical.tables(path)
