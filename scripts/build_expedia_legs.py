"""Build the full Expedia fare-movement table out of core with DuckDB (never in pandas).

Run: uv run python scripts/build_expedia_legs.py [threads]
Input:  data/raw/expedia_flights/itineraries.parquet (82,138,753 itineraries, from `make data`)
Output: data/processed/expedia/legs.parquet, one row per itinerary (`legId`) and search date,
        every route, with the same itinerary's fare 7 days later (`y`, the target) and 7 days
        earlier (`fare_prev`, a feature). Rows without a fare 7 days later are dropped: their
        target is unknown. Deterministic: same input gives the same rows in the same order.

Columns: leg_id, route, departure_date, search_date, fare, seats_remaining (as displayed by
Expedia, 0 to 10, for the cheapest fare of that itinerary that day), non_stop, basic_economy,
offers, days_before, fare_prev, y.
"""

import sys
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "raw" / "expedia_flights" / "itineraries.parquet"
OUT = ROOT / "data" / "processed" / "expedia" / "legs.parquet"
STEP = 7


def build(source: Path = SOURCE, out: Path = OUT, threads: int = 4) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"set threads = {int(threads)}")
    con.execute("set preserve_insertion_order = false")
    start = time.perf_counter()
    con.execute(
        f"""
        create temp table daily as
        select legId as leg_id,
               startingAirport || '-' || destinationAirport as route,
               flightDate as departure_date, searchDate as search_date,
               min(totalFare) as fare,
               arg_min(seatsRemaining, totalFare) as seats_remaining,
               bool_and(isNonStop) as non_stop,
               bool_or(isBasicEconomy) as basic_economy,
               count(*) as offers
        from read_parquet('{source}')
        where totalFare > 0
        group by all
        """
    )
    partial = out.with_suffix(".part")
    con.execute(
        f"""
        copy (
            select d.*, date_diff('day', d.search_date, d.departure_date) as days_before,
                   p.fare as fare_prev, n.fare as y
            from daily d
            join daily n on n.leg_id = d.leg_id
                        and n.search_date = d.search_date + interval {STEP} day
            left join daily p on p.leg_id = d.leg_id
                             and p.search_date = d.search_date - interval {STEP} day
            order by d.search_date, d.route, d.leg_id
        ) to '{partial}' (format parquet, compression zstd)
        """
    )
    partial.rename(out)
    daily_rows = con.execute("select count(*) from daily").fetchone()[0]
    rows, routes = con.execute(
        f"select count(*), count(distinct route) from read_parquet('{out}')"
    ).fetchone()
    return {
        "itinerary_search_days": daily_rows,
        "rows_with_target": rows,
        "routes": routes,
        "seconds": round(time.perf_counter() - start, 1),
    }


if __name__ == "__main__":
    print(build(threads=int(sys.argv[1]) if len(sys.argv) > 1 else 4))
