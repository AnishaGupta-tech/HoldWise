"""External signals: public holidays (as canonical `events`), daily weather, ECB FX rates."""

from pathlib import Path

import duckdb
import holidays
import pandas as pd

from ml.data import canonical

RAW = Path(__file__).resolve().parents[2] / "data" / "raw"


def holiday_events(country: str, years: range, destination: str | None = None) -> pd.DataFrame:
    """Public holidays of `country` as canonical events.

    `announced_at` is set to 1 Jan of the previous year: fixed calendars are public well ahead,
    so a holiday is treated as known at any forecast origin less than a year before it.
    `market` is the country whose residents get the day off; `destination` is set only when the
    holiday is used as a destination-side event.
    """
    rows = [
        {
            "event_id": f"{country}-{day.isoformat()}",
            "announced_at": pd.Timestamp(day.year - 1, 1, 1, tz="UTC"),
            "kind": "public_holiday",
            "name": name,
            "destination": destination,
            "market": country,
            "starts_on": pd.Timestamp(day),
            "ends_on": pd.Timestamp(day),
            "source": f"python-holidays {holidays.__version__}",
        }
        for day, name in sorted(holidays.country_holidays(country, years=list(years)).items())
    ]
    return canonical.validate("events", pd.DataFrame(rows))


def load_weather(site: str) -> pd.DataFrame:
    """Daily mean temperature (C) and precipitation (mm). Observed values: not known in advance,
    so never a feature beyond a few days' horizon."""
    frame = pd.read_csv(RAW / "weather" / f"{site}.csv", skiprows=3)
    frame.columns = ["date", "temperature", "precipitation"]
    frame["date"] = pd.to_datetime(frame["date"])
    return frame


def load_fx() -> pd.DataFrame:
    """Units of each currency per 1 EUR, long format: date, currency, per_eur. Gaps (weekends,
    TARGET holidays) are not filled here; use `to_inr`, which carries the last rate forward."""
    frame = pd.read_csv(RAW / "ecb_fx" / "eurofxref-hist.csv", na_values="N/A")
    frame = frame.loc[:, ~frame.columns.str.startswith("Unnamed")]
    frame["Date"] = pd.to_datetime(frame["Date"])
    long = frame.melt(id_vars="Date", var_name="currency", value_name="per_eur").dropna()
    long = long.rename(columns={"Date": "date"})
    eur = pd.DataFrame({"date": frame["Date"], "currency": "EUR", "per_eur": 1.0})
    return pd.concat([long, eur], ignore_index=True).sort_values(["currency", "date"])


def to_inr(amount: pd.Series, currency: str, dates: pd.Series, fx: pd.DataFrame) -> pd.Series:
    """Convert amounts on given dates to INR using the last ECB rate on or before each date."""
    wide = fx.pivot(index="date", columns="currency", values="per_eur").sort_index().ffill()
    rates = wide["INR"] / wide[currency]
    looked_up = rates.reindex(pd.DatetimeIndex(dates), method="ffill").to_numpy()
    return amount.to_numpy() * looked_up


def airbnb_availability(city: str) -> pd.DataFrame:
    """Share of listings marked available per calendar date, from one forward-looking snapshot.

    Unavailable can mean booked or blocked by the host (docs/DATA_LICENSES.md), so this is a
    supply-tightness signal for one moment, not bookings.
    """
    path = RAW / f"airbnb_{city}" / "calendar.csv.gz"
    query = f"""
        select date, avg(case when available then 1.0 else 0.0 end) as share_available,
               count(*) as listings
        from '{path}' group by date order by date
    """
    frame = duckdb.sql(query).df()
    frame["date"] = pd.to_datetime(frame["date"])
    return frame
