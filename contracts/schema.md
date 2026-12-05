# Canonical data schema

The shared contract between the ML engine (`ml/`, `engine/`) and the backend (`backend/`).
Every data source (TBO uploads, real public datasets, the synthetic world) is mapped into these
five tables before any model sees it. Changes go through a pull request approved by both tracks.

`ml/data/canonical.py` builds its validators by parsing the column tables below, so this file is
the single source of truth. Keep the table format exactly as it is: one table per section, with
the header `| column | type | required | role | meaning |`.

## Conventions

| Rule | Detail |
|---|---|
| Timestamps | `timestamp`: ISO-8601, UTC |
| Dates | `date`: local calendar date at the destination (check-in or departure) |
| Money | Decimal amount plus an ISO-4217 `currency` column on the same row. FX conversion happens downstream from a separate FX reference input, not in these tables |
| Products | `product_type` is `hotel` or `air`. `product_key` identifies one buyable product: hotel id plus room type, or origin-destination plus cabin (plus flight number when known) |
| Units | Hotel: rooms per night of stay. Air: seats |
| Lot | `lot_id` is one pre-bought position (allotment, block, series). Empty means free sale |
| Types | `string`, `int`, `float`, `bool`, `date`, `timestamp`, `enum(a,b,...)` |
| Required | `yes`: the readiness report returns "cannot recommend" if missing. `no`: optional; features that use it switch off and the report says so |

### Roles and leakage

| Role | Meaning |
|---|---|
| `key` | Identifier. Not a model feature |
| `known_at` | When this row's information became available. Exactly one per table. Training and backtests join only rows whose `known_at` is before the forecast origin |
| `feature` | May be used as a model input, subject to the `known_at` rule |
| `outcome` | Revealed after `known_at` (what happened later). Allowed as a training label, **never as a feature** |

## searches

One row per agency search. Look-to-book and unfulfilled demand come from here.

| column | type | required | role | meaning |
|---|---|---|---|---|
| search_id | string | yes | key | Unique search id |
| searched_at | timestamp | yes | known_at | When the search ran |
| agency_id | string | yes | feature | Searching agency (B2B buyer) |
| product_type | enum(hotel,air) | yes | feature | Product searched |
| origin | string | no | feature | Origin airport or city code (air only) |
| destination | string | yes | feature | Destination city or airport code |
| travel_date | date | yes | feature | Check-in or departure date |
| nights | int | no | feature | Length of stay (hotel only) |
| units | int | yes | feature | Rooms or seats requested |
| results_count | int | no | feature | Number of offers returned |
| available | bool | yes | feature | At least one bookable offer was returned. `false` marks a sold-out or no-supply search |
| min_price | float | no | feature | Cheapest offer shown, total for the request |
| currency | string | no | feature | Currency of `min_price` |
| converted_booking_id | string | no | outcome | Booking that followed this search, if any |

## bookings

One row per confirmed booking.

| column | type | required | role | meaning |
|---|---|---|---|---|
| booking_id | string | yes | key | Unique booking id |
| booked_at | timestamp | yes | known_at | When the booking was confirmed |
| agency_id | string | yes | feature | Booking agency |
| supplier_id | string | yes | feature | Supplier that fulfils the booking |
| product_type | enum(hotel,air) | yes | feature | Product booked |
| product_key | string | yes | feature | Buyable product, see Conventions |
| origin | string | no | feature | Origin code (air only) |
| destination | string | yes | feature | Destination code |
| travel_date | date | yes | feature | Check-in or departure date |
| nights | int | no | feature | Length of stay (hotel only) |
| units | int | yes | feature | Rooms or seats |
| sell_price | float | yes | feature | Total price charged to the agency |
| cost_price | float | no | feature | Total cost paid to the supplier |
| currency | string | yes | feature | Currency of both prices |
| refundable | bool | no | feature | Agency can cancel for a refund before `cancel_deadline` |
| cancel_deadline | timestamp | no | feature | Last free cancellation time (hotel) or last ticketing time (air) |
| lot_id | string | no | feature | Pre-bought lot that supplied the booking; empty means free sale |
| status | enum(confirmed,cancelled,no_show,completed) | yes | outcome | Final status |
| cancelled_at | timestamp | no | outcome | When it was cancelled, if it was |

## inventory_snapshots

One row per observation of supplier availability for one product and travel date. Sold-outs are
inferred from here when `searches.available` is missing.

| column | type | required | role | meaning |
|---|---|---|---|---|
| observed_at | timestamp | yes | known_at | When availability was observed |
| supplier_id | string | yes | key | Supplier |
| product_type | enum(hotel,air) | yes | feature | Product |
| product_key | string | yes | key | Buyable product |
| destination | string | yes | feature | Destination code |
| travel_date | date | yes | feature | Night of stay or departure date |
| units_available | int | yes | feature | Units bookable at `observed_at`. `0` means sold out |
| units_held | int | no | feature | Units held in our lots for this product and date |
| price | float | no | feature | Lowest sell price per unit at `observed_at` |
| currency | string | no | feature | Currency of `price` |

## supplier_terms

One row per supplier offer or contract for a product over a validity window. The optimiser
chooses among these.

| column | type | required | role | meaning |
|---|---|---|---|---|
| term_id | string | yes | key | Unique offer or contract id |
| quoted_at | timestamp | yes | known_at | When the offer was made or the contract signed |
| supplier_id | string | yes | feature | Supplier |
| product_type | enum(hotel,air) | yes | feature | Product |
| product_key | string | yes | feature | Buyable product |
| contract_type | enum(free_sale,releasable_allotment,guaranteed_block,air_series,direct_contract) | yes | feature | Commercial model |
| valid_from | date | yes | feature | First travel date covered |
| valid_to | date | yes | feature | Last travel date covered |
| unit_cost | float | yes | feature | Cost per unit (per room-night or per seat) |
| currency | string | yes | feature | Currency of `unit_cost` |
| min_commit_units | int | no | feature | Units per travel date we must pay for; 0 for free sale |
| max_units | int | no | feature | Units per travel date the supplier will hold |
| release_days_before | int | no | feature | Days before travel when unsold units can be returned without charge |
| refund_pct_after_release | float | no | feature | Share of cost refunded for units unsold after the release date, 0 to 1 |
| payment_due_days | int | no | feature | Days after `quoted_at` when payment is due; negative means before |

## events

One row per external event that can move demand: holiday, festival, conference, disruption or
shock.

| column | type | required | role | meaning |
|---|---|---|---|---|
| event_id | string | yes | key | Unique event id |
| announced_at | timestamp | yes | known_at | When the event became public. Fixed holidays: the date the calendar was published, or the start of the data if unknown |
| kind | enum(public_holiday,festival,conference,sport,disruption,weather,fx_shock,other) | yes | feature | Event type |
| name | string | yes | feature | Human-readable name |
| destination | string | no | feature | Affected destination code; empty means global |
| market | string | no | feature | Affected source market (ISO country code), e.g. Indian holidays drive outbound demand |
| starts_on | date | yes | feature | First affected date |
| ends_on | date | yes | feature | Last affected date |
| source | string | yes | key | Where the event came from (library, URL, manual) |

## Mapping: TBO public API names

The names below come from the published API listings (sources T16, T17 in `docs/SOURCES.md`).
Only the operation and field names were checked, not their exact meaning. Confirm with TBO before
building an integration.

| TBO API name | Product | Maps to |
|---|---|---|
| `HotelSearch` | hotel | `searches` |
| `AvailabilityAndPricing`, `PriceChanged` | hotel | `inventory_snapshots.price`, `units_available` |
| `HotelCancellationPolicies`, `LastCancellationDeadline` | hotel | `bookings.cancel_deadline`, `bookings.refundable` |
| `HotelBook`, `HotelBookingDetailBasedOnDate` | hotel | `bookings` |
| `HotelCancel` | hotel | `bookings.status`, `bookings.cancelled_at` |
| `Search` | air | `searches` |
| `FareQuote`, `FareRule` | air | `inventory_snapshots.price`, `bookings.refundable` |
| `Book`, `Ticket`, `GetBookingDetails` | air | `bookings` |
| `GetLastTicketDate` | air | `bookings.cancel_deadline` |
| `ReleasePNR` | air | `bookings.status` = `cancelled` |

## Mapping: Portugal hotel dataset to `bookings`

Source D1 in `docs/SOURCES.md`. Loader: `ml/data/hotel.py`. This shows which columns real data
fills and which only the synthetic world can provide.

| bookings column | From | Note |
|---|---|---|
| booking_id | row number | The data has no booking id |
| booked_at | `arrival_date - lead_time` | Date only; time set to 00:00 UTC |
| agency_id | `agent` | Missing agent means no agent recorded |
| supplier_id, product_key | `hotel` (+ `reserved_room_type` for product_key) | Two hotels |
| product_type | constant `hotel` | |
| destination | constant per hotel | City Hotel and Resort Hotel; D1 gives their regions |
| travel_date | `arrival_date` | |
| nights | `stays_in_week_nights + stays_in_weekend_nights` | |
| units | constant 1 | Room count per booking is not recorded |
| sell_price | `adr * nights` | `adr` is computed over the whole stay, so it is not a booking-time feature |
| currency | constant `EUR` | |
| refundable | `deposit_type != "Non Refund"` | Held out as a feature until the ablation clears it (`docs/DATA_LICENSES.md`) |
| status | `is_canceled`, `reservation_status` | Outcome |
| cancelled_at | `reservation_status_date` when cancelled | Outcome |
| cost_price, cancel_deadline, lot_id | not available | Synthetic world only |

`searches`, `inventory_snapshots` and `supplier_terms` have no public source joined to bookings
(`docs/DATASET_SEARCH.md`, "Still not found"); they come from the synthetic world or from TBO.
Partial real proxies: US and India fare snapshots feed `inventory_snapshots.price` for air;
Inside Airbnb calendars give a destination-level availability signal, not supplier inventory.
