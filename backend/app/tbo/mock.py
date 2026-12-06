"""Local stand-in for the four methods, with response shapes following the 7.0 specification.

All bookings are invented. Run: uv run uvicorn --app-dir backend app.tbo.mock:app --port 8100
"""

import os
import random
from datetime import date, timedelta

from defusedxml import ElementTree
from fastapi import FastAPI, Request, Response

from app import tbo

USER = os.getenv("TBO_MOCK_USER", "mock")
PASSWORD = os.getenv("TBO_MOCK_PASSWORD", "mock")
HOTELS = (("Mock Marina Hotel", "Dubai"), ("Mock Riverside Resort", "Bangkok"))
SESSION = "mock-session"


def _bookings(count: int = 400) -> dict[str, dict]:
    rng = random.Random(7)
    out = {}
    for number in range(count):
        booked = date(2026, 9, 1) + timedelta(days=rng.randrange(90))
        arrival = booked + timedelta(days=rng.randrange(3, 120))
        hotel, city = rng.choice(HOTELS)
        out[str(500000 + number)] = {
            "hotel": hotel,
            "city": city,
            "booked": booked,
            "arrival": arrival,
            "nights": rng.randrange(1, 6),
            "status": rng.choices(["Vouchered", "Confirmed", "Cancelled"], [70, 15, 15])[0],
            "fare": round(rng.uniform(60, 240), 2),
        }
    return out


BOOKINGS = _bookings()


def _local(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _values(root) -> dict[str, str]:
    return {_local(e): (e.text or "").strip() for e in root.iter()}


def _reply(name: str, inner: str, code: str = "01", note: str = "Successful") -> Response:
    xml = (
        f'<soap:Envelope xmlns:soap="{tbo.SOAP}"><soap:Body>'
        f'<{name} xmlns="{tbo.NS}"><Status><StatusCode>{code}</StatusCode>'
        f"<Description>{note}</Description></Status>{inner}</{name}></soap:Body></soap:Envelope>"
    )
    return Response(xml, media_type="application/soap+xml; charset=utf-8")


def _deadline(arrival: date) -> str:
    return f"<LastCancellationDeadline>{arrival - timedelta(days=7)}T00:00:00</LastCancellationDeadline>"


def _by_date(values):
    start, end = date.fromisoformat(values["FromDate"]), date.fromisoformat(values["ToDate"])
    if (end - start).days >= 60:
        return _reply(f"{tbo.BOOKINGS_BY_DATE}Response", "", "02", "Date range exceeds 60 days")
    found = [(i, b) for i, b in BOOKINGS.items() if start <= b["booked"] <= end]
    rows = "".join(
        f"<Booking><Index>{n}</Index><BookingId>{i}</BookingId><ConfirmationNo>MOCK{i}"
        f"</ConfirmationNo><BookingDate>{b['booked']:%d-%b-%Y}</BookingDate>"
        f"<Currency>USD</Currency><AgentMarkup>0.00</AgentMarkup>"
        f"<BookingStatus>{b['status']}</BookingStatus><BookingPrice>{b['fare']}</BookingPrice>"
        "</Booking>"
        for n, (i, b) in enumerate(found, start=1)
    )
    return _reply(f"{tbo.BOOKINGS_BY_DATE}Response", f"<BookingDetail>{rows}</BookingDetail>")


def _detail(values):
    key = values.get("BookingId", "")
    b = BOOKINGS.get(key)
    if b is None:
        return _reply(f"{tbo.BOOKING_DETAIL}Response", "", "02", "Booking not found")
    inner = (
        f'<BookingDetail BookingId="{key}" BookingStatus="{b["status"]}" ConfirmationNo="MOCK{key}">'
        f"<HotelName>{b['hotel']}</HotelName><City>{b['city']}</City>"
        f"<CheckInDate>{b['arrival']}</CheckInDate>"
        f"<CheckOutDate>{b['arrival'] + timedelta(days=b['nights'])}</CheckOutDate>"
        f"<BookingDate>{b['booked']}</BookingDate>"
        f'<HotelCancelPolicies PolicyFormat="Text">{_deadline(b["arrival"])}</HotelCancelPolicies>'
        f'<Roomtype><RoomDetails><RoomRate TotalFare="{b["fare"]}"/></RoomDetails></Roomtype>'
        "<Currency>USD</Currency><NoOfRooms>1</NoOfRooms></BookingDetail>"
    )
    return _reply(f"{tbo.BOOKING_DETAIL}Response", inner)


def _policy(values):
    inner = f'<CancelPolicies PolicyFormat="Nodes">{_deadline(date(2027, 2, 12))}</CancelPolicies>'
    return _reply("HotelCancellationPolicyResponse", inner)


def _pricing(values):
    changed = "true" if values.get("RoomIndex") == "2" else "false"
    available = "false" if changed == "true" else "true"
    inner = (
        f"<ResultIndex>{int(values['ResultIndex'])}</ResultIndex>"
        f"<AvailableForBook>{available}</AvailableForBook><HotelCancellationPolicies>"
        f'<CancelPolicies PolicyFormat="Nodes">{_deadline(date(2027, 2, 12))}</CancelPolicies>'
        f'</HotelCancellationPolicies><PriceVerification Status="Successful" '
        f'PriceChanged="{changed}"/>'
    )
    return _reply("AvailabilityAndPricingResponse", inner)


HANDLERS = {
    tbo.BOOKINGS_BY_DATE: _by_date,
    tbo.BOOKING_DETAIL: _detail,
    tbo.CANCELLATION_POLICY: _policy,
    tbo.AVAILABILITY_AND_PRICING: _pricing,
}

app = FastAPI(title="Mock of TBO Holidays Hotel API 7.0 (read methods)")


@app.post(tbo.PATH)
async def service(request: Request) -> Response:
    try:
        root = ElementTree.fromstring(await request.body())
        credentials = next(e for e in root.iter() if _local(e) == "Credentials")
        values = _values(root)
        action = values["Action"].rsplit("/", 1)[-1]
        if (credentials.get("UserName"), credentials.get("Password")) != (USER, PASSWORD):
            return _reply("Fault", "", "02", "Invalid credentials")
        return HANDLERS[action](values)
    # A malformed request must not expose internals.
    except (StopIteration, KeyError, ValueError, ElementTree.ParseError):
        return Response("bad request", status_code=400)
