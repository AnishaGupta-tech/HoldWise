"""Read-only integration with the TBO Holidays Hotel API, revision 7.0, and a local mock of it."""

NS = "http://TekTravel/HotelBookingApi"
SOAP = "http://www.w3.org/2003/05/soap-envelope"
WSA = "http://www.w3.org/2005/08/addressing"
PATH = "/HotelAPI_V7/HotelService.svc"

# SOAP action names as listed in the specification.
BOOKINGS_BY_DATE = "HotelBookingDetailBasedOnDate"
BOOKING_DETAIL = "HotelBookingDetail"
CANCELLATION_POLICY = "HotelCancellationPolicy"
AVAILABILITY_AND_PRICING = "AvailabilityandPricing"
