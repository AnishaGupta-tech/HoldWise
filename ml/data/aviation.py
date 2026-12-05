"""India city-pair air traffic (parsed from DGCA reports) and EaseMyTrip fare snapshots."""

from pathlib import Path

import duckdb
import pandas as pd
import pandera.pandas as pa

RAW = Path(__file__).resolve().parents[2] / "data" / "raw"

ROUTE_MONTHS = pa.DataFrameSchema(
    {
        "month": pa.Column("datetime64[ns]", coerce=True),
        "origin": pa.Column(str),
        "destination": pa.Column(str),
        "passengers": pa.Column(float, pa.Check.ge(0)),
    },
    unique=["month", "origin", "destination"],
)

FARES = pa.DataFrameSchema(
    {
        "source_city": pa.Column(str),
        "destination_city": pa.Column(str),
        "days_left": pa.Column(int, pa.Check.ge(0)),
        "price": pa.Column(int, pa.Check.gt(0)),
    }
)


def load_domestic_routes(path: Path = RAW / "dgca_domestic_city" / "city.csv") -> pd.DataFrame:
    """One row per month and directed route. Missing passenger counts are left out, not zeroed."""
    frame = pd.read_csv(path)
    frame["month"] = pd.to_datetime({"year": frame["Year"], "month": frame["Month"], "day": 1})
    directions = []
    for origin, destination, count in (
        ("City1", "City2", "PaxToCity2"),
        ("City2", "City1", "PaxFromCity2"),
    ):
        part = frame[["month", origin, destination, count]].copy()
        part.columns = ["month", "origin", "destination", "passengers"]
        directions.append(part)
    routes = pd.concat(directions, ignore_index=True).dropna()
    routes["origin"] = routes["origin"].str.strip().str.upper()
    routes["destination"] = routes["destination"].str.strip().str.upper()
    routes = routes.groupby(["month", "origin", "destination"], as_index=False)["passengers"].sum()
    return ROUTE_MONTHS.validate(routes, lazy=True)


def load_fares(path: Path = RAW / "india_fares" / "Clean_Dataset.csv") -> pd.DataFrame:
    frame = pd.read_csv(path, index_col=0)
    return FARES.validate(frame, lazy=True)


def load_international_routes(
    path: Path = RAW / "dgca_international_city" / "city.csv",
) -> pd.DataFrame:
    """Quarterly India international city-pair passengers, one row per quarter and direction.

    `Year` is two-digit in the source. `quarter_start` is the first month of the calendar quarter;
    whether DGCA quarters are calendar or fiscal is not stated in the file, so treat seasonality
    read from this table with that caveat.
    """
    frame = pd.read_csv(path)
    frame["quarter_start"] = pd.to_datetime(
        {"year": 2000 + frame["Year"], "month": 3 * frame["Quarter"] - 2, "day": 1}
    )
    parts = []
    for origin, destination, count in (
        ("City1", "City2", "PaxToCity2"),
        ("City2", "City1", "PaxFromCity2"),
    ):
        part = frame[["quarter_start", origin, destination, count]].copy()
        part.columns = ["quarter_start", "origin", "destination", "passengers"]
        parts.append(part)
    routes = pd.concat(parts, ignore_index=True).dropna()
    for column in ("origin", "destination"):
        routes[column] = routes[column].str.strip().str.upper()
    return routes.groupby(["quarter_start", "origin", "destination"], as_index=False).sum()


US_FARES = RAW / "us_fares_2026" / "flight_prices.parquet"


def load_us_daily_min(path: Path = US_FARES) -> pd.DataFrame:
    """Cheapest fare per route, departure date and search date (USD), plus offer count.

    Research and education use only (docs/DATA_LICENSES.md). No seat counts in this source, so
    it is not mapped to `inventory_snapshots` (whose `units_available` means seats).
    """
    query = f"""
        select route, origin, destination, departure_date, search_date,
               min(days_before_departure) as days_before,
               min(price_usd)::double as min_fare, count(*) as offers
        from '{path}' where price_usd > 0
        group by all order by route, departure_date, search_date
    """
    frame = duckdb.sql(query).df()
    for column in ("departure_date", "search_date"):
        frame[column] = pd.to_datetime(frame[column])
    return frame


EXPEDIA = RAW / "expedia_flights" / "itineraries.parquet"


def load_expedia_legs(path: Path = EXPEDIA, sample_pct: int = 10) -> pd.DataFrame:
    """Non-stop flights tracked across search dates: one row per leg and search date.

    `legId` identifies one itinerary, so its fare path over search dates is the buy-or-wait
    signal. `seats_remaining` is as displayed by Expedia (0 to 10, capped), the cheapest fare's
    seats. `sample_pct` keeps a deterministic hash sample of legs to bound memory; whole legs are
    kept or dropped, so fare paths stay complete. Declared CC BY 4.0 (docs/DATA_LICENSES.md).
    """
    query = f"""
        select legId as leg_id, startingAirport || '-' || destinationAirport as route,
               flightDate as departure_date, searchDate as search_date,
               min(totalFare) as fare, arg_min(seatsRemaining, totalFare) as seats_remaining,
               bool_or(isBasicEconomy) as basic_economy, count(*) as offers
        from '{path}'
        where isNonStop and totalFare > 0 and hash(legId) % 100 < {int(sample_pct)}
        group by all
    """
    frame = duckdb.sql(query).df()
    for column in ("departure_date", "search_date"):
        frame[column] = pd.to_datetime(frame[column])
    frame["days_before"] = (frame["departure_date"] - frame["search_date"]).dt.days
    return frame.sort_values(["leg_id", "search_date"], ignore_index=True)
