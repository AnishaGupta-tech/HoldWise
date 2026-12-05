"""Hotel booking demand data (Antonio et al., 2019): loading, validation, leakage control."""

from pathlib import Path

import pandas as pd
import pandera.pandas as pa

PATH = Path(__file__).resolve().parents[2] / "data" / "raw" / "hotel_bookings" / "hotel_bookings.csv"

TARGET = "is_canceled"

# Reveal the outcome directly. Never usable as inputs.
OUTCOME_COLUMNS = ("reservation_status", "reservation_status_date")

# Values are recorded as of the day before arrival, so they may not be known at booking time.
POST_BOOKING_COLUMNS = (
    "assigned_room_type",
    "booking_changes",
    "days_in_waiting_list",
    "required_car_parking_spaces",
    "total_of_special_requests",
)

# Allowed only if an ablation shows they do not carry information from after booking.
SUSPECT_COLUMNS = ("country", "deposit_type")

SCHEMA = pa.DataFrameSchema(
    {
        "hotel": pa.Column(str, pa.Check.isin(["City Hotel", "Resort Hotel"])),
        TARGET: pa.Column(int, pa.Check.isin([0, 1])),
        "lead_time": pa.Column(int, pa.Check.ge(0)),
        "adr": pa.Column(float),
        "arrival_date": pa.Column("datetime64[ns]", coerce=True),
        "booking_date": pa.Column("datetime64[ns]", coerce=True),
        "nights": pa.Column(int, pa.Check.ge(0)),
    }
)


def load(path: Path = PATH) -> pd.DataFrame:
    """Return all bookings with derived dates and quality flags. No rows are dropped.

    Identical rows are kept: the data has no booking id, so they may be separate bookings.
    """
    frame = pd.read_csv(path)
    parts = (
        frame["arrival_date_year"].astype(str)
        + "-"
        + frame["arrival_date_month"]
        + "-"
        + frame["arrival_date_day_of_month"].astype(str)
    )
    frame["arrival_date"] = pd.to_datetime(parts, format="%Y-%B-%d")
    frame["booking_date"] = frame["arrival_date"] - pd.to_timedelta(frame["lead_time"], unit="D")
    frame["nights"] = frame["stays_in_week_nights"] + frame["stays_in_weekend_nights"]
    guests = frame["adults"] + frame["children"].fillna(0) + frame["babies"]
    frame["flag_no_guests"] = guests == 0
    frame["flag_no_nights"] = frame["nights"] == 0
    frame["flag_bad_rate"] = (frame["adr"] < 0) | (frame["adr"] > 1000)
    SCHEMA.validate(frame, lazy=True)
    return frame


def booking_time_features(frame: pd.DataFrame, include_suspect: bool = False) -> pd.DataFrame:
    """Columns that are safe to use when predicting at the time of booking.

    `adr` is also excluded: it is computed from all transactions of the stay.
    """
    banned = {TARGET, "adr", "flag_bad_rate", "flag_no_nights", "arrival_date", "booking_date"}
    banned.update(OUTCOME_COLUMNS, POST_BOOKING_COLUMNS)
    if not include_suspect:
        banned.update(SUSPECT_COLUMNS)
    return frame[[column for column in frame.columns if column not in banned]]
