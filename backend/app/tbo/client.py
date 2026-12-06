"""Adapter for four read methods. It never books or cancels, and never reads guest names."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape, quoteattr

import httpx
from defusedxml import ElementTree

from app import tbo

MAX_RANGE_DAYS = 60  # limit stated for HotelBookingDetailBasedOnDate


class TboError(Exception):
    pass


@dataclass(frozen=True)
class Booking:
    booking_id: str
    property: str
    city: str
    booking_date: date
    arrival_date: date
    nights: int
    rooms: int
    status: str
    total_fare: float
    currency: str
    free_cancel_until: datetime | None


@dataclass(frozen=True)
class PriceCheck:
    available: bool
    price_changed: bool
    free_cancel_until: datetime | None


def _local(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _find(root, name: str):
    return next((e for e in root.iter() if _local(e) == name), None)


def _text(root, name: str, default: str | None = None) -> str:
    element = _find(root, name)
    if element is not None and element.text and element.text.strip():
        return element.text.strip()
    if default is None:
        raise TboError(f"response has no {name}")
    return default


def _deadline(root) -> datetime | None:
    value = _text(root, "LastCancellationDeadline", "")
    return datetime.fromisoformat(value) if value else None


class TboHotelClient:
    def __init__(self, base_url: str, user: str, password: str, http: httpx.Client | None = None):
        self.url = base_url.rstrip("/") + tbo.PATH
        self.user, self.password = user, password
        self.http = http or httpx.Client(timeout=30)

    def _call(self, action: str, request_name: str, body: str):
        envelope = (
            f'<soap:Envelope xmlns:soap="{tbo.SOAP}" xmlns:hot="{tbo.NS}">'
            f'<soap:Header xmlns:wsa="{tbo.WSA}">'
            f"<hot:Credentials UserName={quoteattr(self.user)} "
            f"Password={quoteattr(self.password)}></hot:Credentials>"
            f"<wsa:Action>{tbo.NS}/{action}</wsa:Action><wsa:To>{escape(self.url)}</wsa:To>"
            f"</soap:Header><soap:Body><hot:{request_name}>{body}</hot:{request_name}>"
            "</soap:Body></soap:Envelope>"
        )
        response = self.http.post(
            self.url,
            content=envelope.encode(),
            headers={"Content-Type": "application/soap+xml; charset=UTF-8"},
        )
        if response.status_code != 200:
            raise TboError(f"{action} returned HTTP {response.status_code}")
        root = ElementTree.fromstring(response.content)
        status = _find(root, "Status")
        if status is None or _text(status, "StatusCode") != "01":
            detail = "no status" if status is None else _text(status, "Description", "unknown")
            raise TboError(f"{action} failed: {detail}")
        return root

    def booking_ids(self, start: date, end: date) -> list[str]:
        ids: list[str] = []
        while start <= end:
            stop = min(end, start + timedelta(days=MAX_RANGE_DAYS - 1))
            root = self._call(
                tbo.BOOKINGS_BY_DATE,
                f"{tbo.BOOKINGS_BY_DATE}Request",
                f"<hot:FromDate>{start}</hot:FromDate><hot:ToDate>{stop}</hot:ToDate>",
            )
            ids += [_text(e, "BookingId") for e in root.iter() if _local(e) == "Booking"]
            start = stop + timedelta(days=1)
        return list(dict.fromkeys(ids))

    def booking(self, booking_id: str) -> Booking:
        root = self._call(
            tbo.BOOKING_DETAIL,
            f"{tbo.BOOKING_DETAIL}Request",
            f"<hot:BookingId>{escape(booking_id)}</hot:BookingId>",
        )
        detail = _find(root, "BookingDetail")
        if detail is None:
            raise TboError("response has no BookingDetail")
        arrival = date.fromisoformat(_text(detail, "CheckInDate"))
        departure = date.fromisoformat(_text(detail, "CheckOutDate"))
        fares = [float(e.get("TotalFare", 0)) for e in detail.iter() if _local(e) == "RoomRate"]
        return Booking(
            booking_id=booking_id,
            property=_text(detail, "HotelName"),
            city=_text(detail, "City", ""),
            booking_date=date.fromisoformat(_text(detail, "BookingDate")),
            arrival_date=arrival,
            nights=(departure - arrival).days,
            rooms=int(_text(detail, "NoOfRooms", "1")),
            status=detail.get("BookingStatus", ""),
            total_fare=sum(fares),
            currency=_text(detail, "Currency", "USD"),
            free_cancel_until=_deadline(detail),
        )

    def bookings(self, start: date, end: date) -> list[Booking]:
        """One detail call per booking; the list method carries no stay dates."""
        return [self.booking(i) for i in self.booking_ids(start, end)]

    def free_cancel_until(self, session_id: str, result_index: int, room: int) -> datetime | None:
        root = self._call(
            tbo.CANCELLATION_POLICY,
            "HotelCancellationPolicyRequest",
            _option(session_id, result_index, room),
        )
        return _deadline(root)

    def check_price(self, session_id: str, result_index: int, room: int) -> PriceCheck:
        root = self._call(
            tbo.AVAILABILITY_AND_PRICING,
            "AvailabilityAndPricingRequest",
            _option(session_id, result_index, room),
        )
        verification = _find(root, "PriceVerification")
        if verification is None:
            raise TboError("response has no PriceVerification")
        return PriceCheck(
            available=_text(root, "AvailableForBook") == "true",
            price_changed=verification.get("PriceChanged") == "true",
            free_cancel_until=_deadline(root),
        )


def _option(session_id: str, result_index: int, room: int) -> str:
    return (
        f"<hot:ResultIndex>{int(result_index)}</hot:ResultIndex>"
        f"<hot:SessionId>{escape(session_id)}</hot:SessionId>"
        "<hot:OptionsForBooking><hot:FixedFormat>false</hot:FixedFormat>"
        f"<hot:RoomCombination><hot:RoomIndex>{int(room)}</hot:RoomIndex></hot:RoomCombination>"
        "</hot:OptionsForBooking>"
    )
