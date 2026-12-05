"""India city-pair air traffic (parsed from DGCA reports) and EaseMyTrip fare snapshots."""

from pathlib import Path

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
