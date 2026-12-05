"""Hotel booking demand data (Antonio et al., 2019): loading, validation, leakage control."""

from pathlib import Path

import pandas as pd
import pandera.pandas as pa

from ml.data import canonical

PATH = (
    Path(__file__).resolve().parents[2] / "data" / "raw" / "hotel_bookings" / "hotel_bookings.csv"
)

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


DESTINATIONS = {"City Hotel": "PT-CITY", "Resort Hotel": "PT-RESORT"}


def to_bookings(frame: pd.DataFrame) -> pd.DataFrame:
    """Map to the canonical `bookings` table (contracts/schema.md). Prices stay in EUR."""
    # `is_canceled` is also 1 for no-shows; `reservation_status` separates them.
    cancelled = frame["reservation_status"] == "Canceled"
    status = pd.Series("completed", index=frame.index)
    status[cancelled] = "cancelled"
    status[frame["reservation_status"] == "No-Show"] = "no_show"
    out = pd.DataFrame(
        {
            "booking_id": frame.index.astype(str),
            "booked_at": frame["booking_date"].dt.tz_localize("UTC"),
            "agency_id": frame["agent"].fillna(-1).astype(int).astype(str).replace("-1", "none"),
            "supplier_id": frame["hotel"].map(DESTINATIONS),
            "product_type": "hotel",
            "product_key": frame["hotel"].map(DESTINATIONS) + ":" + frame["reserved_room_type"],
            "destination": frame["hotel"].map(DESTINATIONS),
            "travel_date": frame["arrival_date"],
            "nights": frame["nights"],
            "units": 1,
            "sell_price": frame["adr"] * frame["nights"],
            "currency": "EUR",
            "refundable": frame["deposit_type"] != "Non Refund",
            "status": status,
            "cancelled_at": pd.to_datetime(frame["reservation_status_date"])
            .where(cancelled)
            .dt.tz_localize("UTC"),
        }
    )
    return canonical.validate("bookings", out)


def stay_nights(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per booking and night stayed: hotel, night, booking_date, cancel_date.

    `cancel_date` is set only for cancelled bookings (no-shows held the room, so they count as
    sold). It is used to rebuild what was on the books
    at a past origin (a cancellation before the origin was known then), never as a feature.
    Day-use bookings (0 nights) occupy no night and are left out.
    """
    stays = frame[frame["nights"] > 0]
    cancel = pd.to_datetime(stays["reservation_status_date"]).where(
        stays["reservation_status"] == "Canceled"
    )
    rows = stays.index.repeat(stays["nights"])
    out = pd.DataFrame(
        {
            "hotel": stays.loc[rows, "hotel"].to_numpy(),
            "night": stays.loc[rows, "arrival_date"].to_numpy(),
            "booking_date": stays.loc[rows, "booking_date"].to_numpy(),
            "cancel_date": cancel.loc[rows].to_numpy(),
        }
    )
    offset = pd.Series(rows).groupby(rows).cumcount().to_numpy()
    out["night"] = out["night"] + pd.to_timedelta(offset, unit="D")
    return out


def rooms_sold(nights: pd.DataFrame, origin: pd.Timestamp | None = None) -> pd.DataFrame:
    """Rooms occupied per hotel and night by bookings not cancelled.

    With `origin`: what was on the books at the start of that day (booked before it and not
    cancelled before it). Without: the final count. Nights with no bookings are absent.
    """
    if origin is None:
        live = nights[nights["cancel_date"].isna()]
    else:
        live = nights[
            (nights["booking_date"] < origin)
            & (nights["cancel_date"].isna() | (nights["cancel_date"] >= origin))
        ]
    return live.groupby(["hotel", "night"]).size().rename("rooms").reset_index()
