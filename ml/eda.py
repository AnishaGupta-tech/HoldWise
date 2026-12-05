"""Exploration of every downloaded dataset. Writes ml/reports/eda.json and eda.md.

Run: uv run python -m ml.eda
Every number in the outputs is computed here from the raw files; nothing is typed in by hand.
Phase 3 (synthetic world) reads its fitted parameters from eda.json.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.data import aviation, external, hotel, retail

REPORTS = Path(__file__).resolve().parent / "reports"
LEAD_BUCKETS = [0, 7, 30, 90, 180, 365, 10_000]


def _r(value, digits=4):
    return round(float(value), digits)


def hotel_stats() -> dict:
    frame = hotel.load()
    nights = hotel.stay_nights(frame)
    final = hotel.rooms_sold(nights)
    final = final[final["night"].between("2015-08-01", "2017-08-31")]  # full coverage only
    cancelled = frame["reservation_status"] == "Canceled"
    out = {}
    for name, part in frame.groupby("hotel"):
        sold = final[final["hotel"] == name].set_index("night")["rooms"]
        lead = part["lead_time"]
        bucket = pd.cut(lead, LEAD_BUCKETS, right=False)
        cancel_by_lead = cancelled[part.index].groupby(bucket, observed=True).mean()
        month_index = sold.groupby(sold.index.month).mean() / sold.mean()
        dow_index = sold.groupby(sold.index.day_of_week).mean() / sold.mean()
        peak = sold.max()
        # Booking curve: share of the final rooms already on the books d days before the night.
        kept = nights[(nights["hotel"] == name) & nights["cancel_date"].isna()]
        days_ahead = (kept["night"] - kept["booking_date"]).dt.days
        curve = {d: _r((days_ahead > d).mean()) for d in (0, 7, 14, 30, 60, 90, 120, 180, 365)}
        adr = part[part["adr"].between(0, 1000)]
        adr_month = adr.groupby(adr["arrival_date"].dt.month)["adr"].median()
        rooms_month = sold.groupby(sold.index.month).mean()
        out[name] = {
            "bookings": len(part),
            "nights_covered": len(sold),
            "rooms_per_night": {
                "mean": _r(sold.mean(), 1),
                "max": int(peak),
                "p95": _r(sold.quantile(0.95), 1),
            },
            "share_nights_within_2pct_of_max": _r((sold >= 0.98 * peak).mean()),
            "lead_time_days_quantiles": {
                str(q): _r(lead.quantile(q), 1) for q in (0.1, 0.25, 0.5, 0.75, 0.9)
            },
            "lead_time_share_by_bucket": {
                str(k): _r(v) for k, v in bucket.value_counts(normalize=True).sort_index().items()
            },
            "stay_nights_quantiles": {
                str(q): _r(part["nights"].quantile(q), 1) for q in (0.25, 0.5, 0.75, 0.9)
            },
            "cancel_rate": _r(cancelled[part.index].mean()),
            "no_show_rate": _r((part["reservation_status"] == "No-Show").mean()),
            "cancel_rate_by_lead_bucket": {str(k): _r(v) for k, v in cancel_by_lead.items()},
            "month_index": {int(k): _r(v) for k, v in month_index.items()},
            "dow_index_mon0": {int(k): _r(v) for k, v in dow_index.items()},
            "booking_curve_share_on_books_by_days_before": curve,
            "median_adr_eur_by_month": {int(k): _r(v, 2) for k, v in adr_month.items()},
            "corr_monthly_rooms_vs_median_adr": _r(np.corrcoef(rooms_month, adr_month)[0, 1]),
        }
    holiday_nights = set(external.holiday_events("PT", range(2015, 2018))["starts_on"])
    for name, stats in out.items():
        sold = final[final["hotel"] == name].set_index("night")["rooms"]
        flag = sold.index.isin(holiday_nights)
        stats["holiday_vs_other_rooms_ratio"] = _r(sold[flag].mean() / sold[~flag].mean())
    return out


def weather_stats() -> dict:
    final = hotel.rooms_sold(hotel.stay_nights(hotel.load()))
    out = {}
    for name, site in (("Resort Hotel", "faro"), ("City Hotel", "lisbon")):
        weather = external.load_weather(site).set_index("date")
        sold = final[final["hotel"] == name].set_index("night")["rooms"]
        joined = weather.join(sold, how="inner")
        out[name] = {
            "site_assumed_unverified": site,
            "corr_temperature_rooms": _r(joined["temperature"].corr(joined["rooms"])),
            "note": "Observed weather is not known weeks ahead; exploration only, not a feature.",
        }
    return out


def us_fare_stats() -> dict:
    daily = aviation.load_us_daily_min()
    key = ["route", "departure_date"]
    daily["rel"] = daily["min_fare"] / daily.groupby(key)["min_fare"].transform("mean")
    buckets = pd.cut(daily["days_before"], [6, 14, 30, 60, 90, 120, 181])
    by_days = daily.groupby(buckets, observed=True)["rel"].median()
    daily = daily.sort_values([*key, "search_date"])
    later = daily.groupby(key)["min_fare"].shift(-7)
    change = np.log(later / daily["min_fare"]).dropna()
    return {
        "rows_route_departure_search": len(daily),
        "routes": int(daily["route"].nunique()),
        "search_dates": [
            str(daily["search_date"].min().date()),
            str(daily["search_date"].max().date()),
        ],
        "median_fare_relative_to_flight_mean_by_days_before": {
            str(k): _r(v) for k, v in by_days.items()
        },
        "log_change_7_search_rows_later": {
            "share_up": _r((change > 0).mean()),
            "share_down": _r((change < 0).mean()),
            "share_same": _r((change == 0).mean()),
            "std": _r(change.std()),
        },
    }


def india_stats() -> dict:
    fares = aviation.load_fares()
    buckets = pd.cut(fares["days_left"], [0, 3, 7, 14, 30, 50])
    by_days = fares.groupby(buckets, observed=True)["price"].median()
    monthly = aviation.load_domestic_routes().groupby("month")["passengers"].sum()
    month_index = monthly.groupby(monthly.index.month).mean() / monthly.mean()
    intl = aviation.load_international_routes()
    year = intl["quarter_start"].dt.year
    yearly = intl.groupby(year)["passengers"].sum()
    quarters = intl.groupby(year)["quarter_start"].nunique()
    return {
        "easemytrip_median_inr_by_days_left": {str(k): _r(v, 0) for k, v in by_days.items()},
        "dgca_domestic_months": int(monthly.size),
        "dgca_domestic_month_index": {int(k): _r(v) for k, v in month_index.items()},
        "dgca_international_passengers_by_year_full_years_only": {
            int(y): _r(v, 0) for y, v in yearly.items() if quarters[y] == 4
        },
    }


def retail_stats() -> dict:
    frame = retail.load_daily("train", series=2000)
    out = frame["stockout_hours"] > 0
    series = [frame["store_id"], frame["product_id"]]
    return {
        "series_sampled": 2000,
        "share_days_with_stockout": _r(out.mean()),
        "mean_sales_stockout_day_over_other_day": _r(
            frame.loc[out, "sale_amount"].mean() / frame.loc[~out, "sale_amount"].mean()
        ),
        "share_series_never_stocked_out": _r((~out).groupby(series).all().mean()),
    }


def airbnb_stats() -> dict:
    out = {}
    for city in ("bangkok", "singapore", "istanbul"):
        frame = external.airbnb_availability(city)
        monthly = frame.groupby(frame["date"].dt.to_period("M"))["share_available"].mean()
        out[city] = {
            "dates": [str(frame["date"].min().date()), str(frame["date"].max().date())],
            "share_available_by_month": {str(k): _r(v) for k, v in monthly.items()},
        }
    return out


def fx_stats() -> dict:
    wide = external.load_fx().pivot(index="date", columns="currency", values="per_eur")
    inr_eur = wide["INR"].dropna()
    inr_usd = (wide["INR"] / wide["USD"]).dropna()
    return {
        "latest_date": str(inr_eur.index.max().date()),
        "inr_per_eur_latest": _r(inr_eur.iloc[-1], 2),
        "inr_per_usd_latest": _r(inr_usd.iloc[-1], 2),
        "inr_per_eur_2015_2017_range": [
            _r(inr_eur["2015":"2017"].min(), 2),
            _r(inr_eur["2015":"2017"].max(), 2),
        ],
    }


def to_markdown(report: dict) -> str:
    lines = ["# Data exploration", "", "Generated by `ml/eda.py`. Do not edit by hand.", ""]
    for section, content in report.items():
        lines += [f"## {section}", "", "```json", json.dumps(content, indent=1), "```", ""]
    return "\n".join(lines)


def main() -> None:
    report = {
        "hotel_portugal_real": hotel_stats(),
        "weather_real_exploration_only": weather_stats(),
        "us_fares_real_research_use_only": us_fare_stats(),
        "india_air_real": india_stats(),
        "freshretail_real": retail_stats(),
        "airbnb_real": airbnb_stats(),
        "fx_ecb_real": fx_stats(),
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "eda.json").write_text(json.dumps(report, indent=2) + "\n")
    (REPORTS / "eda.md").write_text(to_markdown(report))


if __name__ == "__main__":
    main()
