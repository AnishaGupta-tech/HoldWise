# Integration

## Sign-in and roles

| Role | Can |
|---|---|
| viewer | Read portfolio, positions, radar, ledger |
| buyer | Also run allocations |
| approver | Also record decisions |

Passwords are stored as scrypt hashes and tokens as SHA-256 digests. Five failures for the same name from the same caller lock that pair for 15 minutes. The decision ledger takes the actor from the session. A TBO deployment would replace this with its own single sign-on.

## TBO Holidays Hotel API

Source: [Hotel API 7.0, revision dated Feb 2018](https://api.tbotechnology.in/pdf/TBOHolidays_HotelAPI_v7.pdf). It may not be the current version. We have no credentials and have not called TBO. The adapter in `backend/app/tbo/` is tested only against our mock.

| Method | Used for |
|---|---|
| `HotelBookingDetailBasedOnDate` | Booking ids by booking date, at most 60 days per request (p65) |
| `HotelBookingDetail` | Stay dates, status, fare, free-cancellation deadline (pp61-64) |
| `HotelCancellationPolicy` | `LastCancellationDeadline` (p34) |
| `AvailabilityandPricing` | Whether the price changed before commitment |

The adapter sends no booking or cancellation calls and does not read guest details.

Gaps found while building:

- We found no field giving the date a booking was cancelled. Booking pace needs it.
- The list method has no stay dates, so history needs one detail call per booking.
- Searches, sold-outs and look-to-book are not covered by these methods.
- The air interface is not built.

```bash
make mock    # mock service on :8100, invented bookings
```

## Assistants (Model Context Protocol)

Five tools: portfolio, position, opportunities, allocation plan, decision ledger. None records a decision. The token's role applies.

```bash
make user NAME=assistant ROLE=viewer
make token NAME=assistant
```

Client configuration:

```json
{
  "mcpServers": {
    "inventory-desk": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/prebuy-iq", "python", "-m", "app.mcp_server"],
      "env": { "PYTHONPATH": "backend", "INVENTORY_TOKEN": "paste-token-here" }
    }
  }
}
```
