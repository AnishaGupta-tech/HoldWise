import pytest

from ml.data import aviation, hotel

needs_data = pytest.mark.skipif(not hotel.PATH.exists(), reason="run `make data` first")


@needs_data
def test_hotel_counts_match_the_published_paper():
    frame = hotel.load()
    assert frame["hotel"].value_counts().to_dict() == {"City Hotel": 79330, "Resort Hotel": 40060}
    assert str(frame["arrival_date"].min().date()) == "2015-07-01"
    assert str(frame["arrival_date"].max().date()) == "2017-08-31"


@needs_data
def test_booking_time_features_contain_no_leaking_columns():
    features = set(hotel.booking_time_features(hotel.load()).columns)
    banned = {hotel.TARGET, "adr", *hotel.OUTCOME_COLUMNS, *hotel.POST_BOOKING_COLUMNS}
    assert not features & banned
    assert not features & set(hotel.SUSPECT_COLUMNS)
    assert "lead_time" in features


@needs_data
def test_domestic_routes_are_unique_per_month():
    routes = aviation.load_domestic_routes()
    assert not routes.duplicated(["month", "origin", "destination"]).any()
    assert routes["month"].min().year == 2015


@needs_data
def test_fares_load():
    assert len(aviation.load_fares()) == 300153
