from datetime import date

import pytest
from app.tbo.client import TboError, TboHotelClient
from app.tbo.mock import BOOKINGS, app
from fastapi.testclient import TestClient


def make(password="mock"):
    return TboHotelClient("http://testserver", "mock", password, http=TestClient(app))


def test_long_ranges_are_split_and_complete():
    ids = make().booking_ids(date(2026, 9, 1), date(2026, 11, 29))
    assert sorted(ids) == sorted(BOOKINGS)


def test_booking_maps_without_guest_data():
    booking = make().booking("500000")
    source = BOOKINGS["500000"]
    assert booking.arrival_date == source["arrival"]
    assert booking.nights == source["nights"]
    assert booking.free_cancel_until.date() < booking.arrival_date
    assert not any("guest" in field for field in booking.__dataclass_fields__)


def test_price_change_is_reported():
    client = make()
    assert client.check_price("mock-session", 1, 1).price_changed is False
    changed = client.check_price("mock-session", 1, 2)
    assert changed.price_changed and not changed.available
    assert client.free_cancel_until("mock-session", 1, 1) is not None


def test_failures_raise():
    with pytest.raises(TboError):
        make("wrong").booking("500000")
    with pytest.raises(TboError):
        make().booking("1")


def test_entity_expansion_is_refused():
    attack = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY b "bbbb">]><a>&b;</a>'
    assert TestClient(app).post("/HotelAPI_V7/HotelService.svc", content=attack).status_code == 400
