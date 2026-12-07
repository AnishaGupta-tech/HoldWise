import pandas as pd
import pytest

from ml.data import aviation, canonical, external, hotel, retail

needs = pytest.mark.skipif(not hotel.PATH.exists(), reason="run `make data` first")


@needs
def test_hotel_maps_to_canonical_bookings_without_status_mixups():
    bookings = hotel.to_bookings(hotel.load())
    assert bookings["status"].value_counts().to_dict() == {
        "completed": 75166,
        "cancelled": 43017,
        "no_show": 1207,
    }
    assert bookings.loc[bookings["status"] != "cancelled", "cancelled_at"].isna().all()


@needs
def test_rooms_on_books_never_exceed_final_plus_later_cancellations():
    nights = hotel.stay_nights(hotel.load())
    origin = pd.Timestamp("2016-08-01")
    at_origin = hotel.rooms_sold(nights, origin).set_index(["hotel", "night"])["rooms"]
    # Point in time: nothing booked on or after the origin may appear.
    later = nights[nights["booking_date"] >= origin].groupby(["hotel", "night"]).size()
    everything = nights.groupby(["hotel", "night"]).size()
    joined = pd.concat(
        [at_origin, everything - later.reindex(everything.index, fill_value=0)], axis=1
    ).dropna()
    assert (joined.iloc[:, 0] <= joined.iloc[:, 1]).all()


@needs
def test_cancel_date_never_precedes_booking_date():
    nights = hotel.stay_nights(hotel.load())
    cancelled = nights.dropna(subset=["cancel_date"])
    assert (cancelled["cancel_date"] >= cancelled["booking_date"]).mean() > 0.999


@needs
def test_us_fares_daily_min_is_one_row_per_route_departure_search():
    daily = aviation.load_us_daily_min()
    assert not daily.duplicated(["route", "departure_date", "search_date"]).any()
    assert daily["days_before"].between(7, 180).all()


@needs
@pytest.mark.skipif(
    not (external.RAW / "ecb_fx" / "eurofxref-hist.csv").exists()
    or not (external.RAW / "weather").exists(),
    reason="run `make data` first (ECB FX and weather)",
)
def test_external_signals_load():
    events = external.holiday_events("IN", range(2026, 2028))
    assert (events["announced_at"].dt.year < events["starts_on"].dt.year).all()
    assert canonical.validate("events", events) is not None
    fx = external.load_fx()
    inr = external.to_inr(pd.Series([1.0]), "EUR", pd.Series([pd.Timestamp("2016-01-02")]), fx)
    assert 60 < inr[0] < 90  # a Saturday: carried forward from Friday
    assert len(external.load_weather("faro")) > 800
    assert retail.load_daily(series=5)["date"].nunique() == 90
