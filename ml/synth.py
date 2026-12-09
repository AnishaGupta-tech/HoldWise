"""Seeded synthetic TBO-like world with known true demand. SYNTHETIC: never presented as real.

Run: uv run python -m ml.synth [seed]
Writes data/processed/synthetic/seed<seed>/*.parquet (the five canonical tables plus `truth`,
`products` and `event_multipliers`) and ml/reports/synthetic_assumptions.md listing every
parameter and its origin.

Why it exists: only here is true (unconstrained) demand known, so sold-out correction, price
elasticity and buying decisions can be scored against the truth.

Model, per product p and travel date t (one unit = one room-night or one seat):
    season(p, t) = month_shape(dest, t) * market_month(t) * dow(p, t) * holiday(t)
    price(p, t)  = ref_price(p) * season ** PRICE_SEASON_POWER * lognormal noise
    mean(p, t)   = base(p) * season * events * (1 + growth) ** years * (price / ref) ** elasticity
    demand(p, t) ~ Poisson(mean * gamma noise * destination-week shock)   (negative binomial)
Requests arrive at lead times drawn from the fitted lead-time distribution. Requests after the
product's capacity is reached are refused (sold out) and appear only as unavailable searches.
"""

import json
import sys
from pathlib import Path

import holidays
import numpy as np
import pandas as pd

from ml.data import canonical

ROOT = Path(__file__).resolve().parents[1]
EDA = ROOT / "ml" / "reports" / "eda.json"
OUT = ROOT / "data" / "processed" / "synthetic"
REPORTS = ROOT / "ml" / "reports"

START, END = pd.Timestamp("2024-01-01"), pd.Timestamp("2026-12-31")

# Assumptions (not fitted). Each one is listed in synthetic_assumptions.md.
ASSUMED = {
    "destinations_and_peak_month": {"DXB": 1, "BKK": 12, "SIN": 7, "IST": 7},
    "hotels_per_destination": 3,
    "hotel_base_rooms_per_night_range": [15, 60],
    "air_routes": ["DEL-DXB", "BOM-DXB", "DEL-BKK", "BOM-SIN", "DEL-IST"],
    "air_base_seats_per_day_range": [60, 150],
    "ref_price_inr": {
        "hotel": {"DXB": 9500, "BKK": 5500, "SIN": 12000, "IST": 7000},
        "air": {"DXB": 14000, "BKK": 13000, "SIN": 15000, "IST": 26000},
    },
    "capacity_over_base": 1.5,
    "elasticity_range": {"hotel": [-1.8, -0.8], "air": [-1.4, -0.6]},
    "price_season_power": 0.5,
    "price_noise_sd": 0.08,
    "demand_gamma_shape": 25.0,
    "destination_week_shock_sd": 0.10,
    "india_holiday_uplift_within_2_days": 1.15,
    "disruptions_per_destination_year": 1.0,
    "disruption_multiplier_range": [0.4, 0.8],
    "disruption_days_range": [7, 28],
    "disruption_notice_days_range": [0, 7],
    "festivals_per_destination_year": 1.0,
    "festival_multiplier_range": [1.3, 1.6],
    "festival_days": 7,
    "festival_notice_days_range": [120, 300],
    "air_lead_time_scale_vs_hotel": 0.6,
    "air_cancel_rate_scale_vs_hotel": 0.5,
    "air_dow_flat": True,
    "share_refundable": 0.85,
    "nonrefundable_cancel_scale": 0.1,
    "lead_time_tail_days_p99_p100": [365, 540],
    "agencies": 300,
    "agency_zipf_a": 1.3,
    "free_sale_cost_share_of_price": 0.88,
    "terms": {
        "releasable_allotment": {
            "cost_share": 0.84,
            "release_days_before": 21,
            "refund_after_release": 0.0,
            "pay_share_upfront": 0.2,
        },
        "guaranteed_block": {
            "cost_share": 0.78,
            "release_days_before": None,
            "refund_after_release": 0.0,
            "pay_share_upfront": 1.0,
        },
        "air_series": {
            "cost_share": 0.82,
            "release_days_before": 30,
            "refund_after_release": 0.5,
            "pay_share_upfront": 0.25,
        },
    },
    "cancellations_free_capacity": False,
    "snapshot_weekday_and_horizon_days": ["Monday", 180],
}


# Harsher world for stress tests (item: risk limit must be able to bind). Overrides ASSUMED.
# Direct contract (engine only: not used to generate any synthetic data). A volume commitment
# with the hotel at a lower cost; units below the minimum take are paid even if unsold; no
# release. ASSUMED, no public source.
DIRECT_CONTRACT = {
    "cost_share": 0.74,
    "min_take_share": 0.8,
    "release_days_before": None,
    "refund_after_release": 0.0,
    "pay_share_upfront": 0.1,
}

STRESS = {
    "disruptions_per_destination_year": 3.0,
    "disruption_multiplier_range": [0.2, 0.6],
    "disruption_days_range": [14, 45],
    "disruption_notice_days_range": [0, 3],
    "global_week_shock_sd": 0.30,
    "free_sale_cost_share_of_price": 0.80,
    "demand_shortfall_from_and_multiplier": ["2026-03-01", 0.8],
    "terms": {
        "releasable_allotment": {
            "cost_share": 0.86,
            "release_days_before": 45,
            "refund_after_release": 0.0,
            "pay_share_upfront": 0.4,
        },
        "guaranteed_block": {
            "cost_share": 0.82,
            "release_days_before": None,
            "refund_after_release": 0.0,
            "pay_share_upfront": 1.0,
        },
        "air_series": {
            "cost_share": 0.85,
            "release_days_before": 45,
            "refund_after_release": 0.25,
            "pay_share_upfront": 0.5,
        },
    },
}
# Destinations and routes never used in development, for the unseen-data proof.
UNSEEN = {
    "destinations_and_peak_month": {"MLE": 2, "KUL": 8, "CMB": 1, "BCN": 7},
    "air_routes": ["DEL-MLE", "BOM-KUL", "DEL-CMB", "BOM-BCN", "BLR-KUL"],
    "ref_price_inr": {
        "hotel": {"MLE": 16000, "KUL": 6500, "CMB": 6000, "BCN": 11000},
        "air": {"MLE": 15000, "KUL": 14000, "CMB": 11000, "BCN": 32000},
    },
}
PROFILES = {"base": {}, "stress": STRESS, "unseen": UNSEEN}


def world_name(seed: int, profile: str = "base") -> str:
    return f"seed{seed}" if profile == "base" else f"{profile}{seed}"


def _mean_of(city: dict, resort: dict) -> dict:
    return {k: (city[k] + resort[k]) / 2 for k in city}


def fitted(eda: dict) -> dict:
    """Parameters read from real data (ml/reports/eda.json)."""
    city = eda["hotel_portugal_real"]["City Hotel"]
    resort = eda["hotel_portugal_real"]["Resort Hotel"]
    years = eda["india_air_real"]["dgca_international_passengers_by_year_full_years_only"]
    prev, last = sorted(years)[-2:]
    return {
        "lead_time_quantiles_days (Portugal hotels, mean of both)": _mean_of(
            city["lead_time_days_quantiles"], resort["lead_time_days_quantiles"]
        ),
        "cancel_rate_by_lead_bucket (Portugal hotels, mean of both)": _mean_of(
            city["cancel_rate_by_lead_bucket"], resort["cancel_rate_by_lead_bucket"]
        ),
        "no_show_rate (Portugal hotels, mean of both)": (
            city["no_show_rate"] + resort["no_show_rate"]
        )
        / 2,
        "destination_month_shape (Portugal City Hotel, rotated to each peak month)": city[
            "month_index"
        ],
        "hotel_dow_index (Portugal City Hotel)": city["dow_index_mon0"],
        "market_month_index (DGCA India domestic passengers)": eda["india_air_real"][
            "dgca_domestic_month_index"
        ],
        f"annual_growth (DGCA India international, {prev} to {last})": years[last] / years[prev]
        - 1,
    }


def _value(fit: dict, prefix: str):
    return next(v for k, v in fit.items() if k.startswith(prefix))


def products(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    lo, hi = ASSUMED["hotel_base_rooms_per_night_range"]
    for dest in ASSUMED["destinations_and_peak_month"]:
        for i in range(ASSUMED["hotels_per_destination"]):
            key = f"H-{dest}-{i + 1}:std"
            rows.append((key, "hotel", dest, None, rng.uniform(lo, hi)))
    lo, hi = ASSUMED["air_base_seats_per_day_range"]
    for route in ASSUMED["air_routes"]:
        origin, dest = route.split("-")
        rows.append((f"A-{route}:economy", "air", dest, origin, rng.uniform(lo, hi)))
    frame = pd.DataFrame(
        rows, columns=["product_key", "product_type", "destination", "origin", "base"]
    )
    frame["supplier_id"] = "SUP-" + frame["product_key"].str.split(":").str[0]
    frame["capacity"] = np.ceil(frame["base"] * ASSUMED["capacity_over_base"]).astype(int)
    prices = ASSUMED["ref_price_inr"]
    frame["ref_price"] = [
        prices[t][d] for t, d in zip(frame["product_type"], frame["destination"], strict=True)
    ]
    ranges = ASSUMED["elasticity_range"]
    frame["elasticity"] = [rng.uniform(*ranges[t]) for t in frame["product_type"]]
    return frame


def events(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    years = list(range(START.year, END.year + 1))
    for day, name in sorted(holidays.country_holidays("IN", years=years).items()):
        rows.append(
            {
                "event_id": f"IN-{day}",
                "announced_at": pd.Timestamp(day.year - 1, 1, 1),
                "kind": "public_holiday",
                "name": name,
                "destination": None,
                "market": "IN",
                "starts_on": pd.Timestamp(day),
                "ends_on": pd.Timestamp(day),
                "source": f"python-holidays {holidays.__version__}",
                "multiplier": np.nan,
            }
        )
    span = (END - START).days
    for dest in ASSUMED["destinations_and_peak_month"]:
        for kind in ("disruption", "festival"):
            rate = ASSUMED[f"{kind}s_per_destination_year"]
            for n in range(rng.poisson(rate * len(years))):
                start = START + pd.Timedelta(days=int(rng.integers(0, span)))
                if kind == "disruption":
                    days = int(rng.integers(*ASSUMED["disruption_days_range"]))
                    mult = rng.uniform(*ASSUMED["disruption_multiplier_range"])
                    notice = int(rng.integers(*ASSUMED["disruption_notice_days_range"]))
                else:
                    days = ASSUMED["festival_days"]
                    mult = rng.uniform(*ASSUMED["festival_multiplier_range"])
                    notice = int(rng.integers(*ASSUMED["festival_notice_days_range"]))
                rows.append(
                    {
                        "event_id": f"{dest}-{kind}-{n}",
                        "announced_at": start - pd.Timedelta(days=notice),
                        "kind": kind,
                        "name": f"Synthetic {kind} {dest} {n}",
                        "destination": dest,
                        "market": None,
                        "starts_on": start,
                        "ends_on": start + pd.Timedelta(days=days - 1),
                        "source": "synthetic",
                        "multiplier": mult,
                    }
                )
    frame = pd.DataFrame(rows)
    frame["announced_at"] = pd.to_datetime(frame["announced_at"]).dt.tz_localize("UTC")
    return frame


def _lead_sampler(fit: dict, scale: float):
    q = _value(fit, "lead_time_quantiles")
    tail = ASSUMED["lead_time_tail_days_p99_p100"]
    probs = [0.0, *[float(k) for k in q], 0.99, 1.0]
    days = [0.0, *[scale * v for v in q.values()], scale * tail[0], scale * tail[1]]
    return lambda u: np.interp(u, probs, days)


def cancel_prob(fit: dict, lead: np.ndarray) -> np.ndarray:
    table = _value(fit, "cancel_rate_by_lead_bucket")
    edges = [int(k.strip("[)").split(",")[0]) for k in table]
    rates = np.array(list(table.values()))
    return rates[np.searchsorted(edges, lead, side="right") - 1]


def _season(fit: dict, product, dates: pd.DatetimeIndex, holiday_mult: np.ndarray) -> np.ndarray:
    shape = _value(fit, "destination_month_shape")
    market = _value(fit, "market_month_index")
    peak_src = int(max(shape, key=lambda m: shape[m]))
    peak = ASSUMED["destinations_and_peak_month"][product.destination]
    month = ((dates.month - peak + peak_src - 1) % 12) + 1
    season = np.array([shape[str(m)] for m in month])
    season = season * np.array([market[str(m)] for m in dates.month])
    if product.product_type == "hotel" or not ASSUMED["air_dow_flat"]:
        dow = _value(fit, "hotel_dow_index")
        season = season * np.array([dow[str(d)] for d in dates.day_of_week])
    return season * holiday_mult


def generate(seed: int = 0, profile: str = "base") -> dict[str, pd.DataFrame]:
    """Generate one world. `profile` overrides ASSUMED (see PROFILES) for this call only."""
    global ASSUMED
    saved = ASSUMED
    ASSUMED = {**saved, **PROFILES[profile]}
    try:
        return _generate(seed)
    finally:
        ASSUMED = saved


def effective(profile: str = "base") -> dict:
    return {**ASSUMED, **PROFILES[profile]}


def _generate(seed: int) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    fit = fitted(json.loads(EDA.read_text()))
    prods = products(rng)
    evs = events(rng)
    dates = pd.date_range(START, END, freq="D")
    growth = _value(fit, "annual_growth")

    near_holiday = np.zeros(len(dates), bool)
    for day in evs.loc[evs["kind"] == "public_holiday", "starts_on"]:
        near_holiday |= np.abs((dates - day).days) <= 2
    holiday_mult = np.where(near_holiday, ASSUMED["india_holiday_uplift_within_2_days"], 1.0)
    weeks = ((dates - START).days // 7).to_numpy()
    shock_sd = ASSUMED["destination_week_shock_sd"]
    shocks = {
        d: np.exp(rng.normal(0, shock_sd, weeks.max() + 1))
        for d in ASSUMED["destinations_and_peak_month"]
    }
    years = ((dates - START).days / 365.25).to_numpy()
    shape_k = ASSUMED["demand_gamma_shape"]
    global_sd = ASSUMED.get("global_week_shock_sd", 0.0)
    if global_sd > 0:  # drawn only when used, so base worlds keep their random sequence
        global_shock = np.exp(rng.normal(0, global_sd, weeks.max() + 1))
        shocks = {d: v * global_shock for d, v in shocks.items()}
    shortfall = np.ones(len(dates))
    if "demand_shortfall_from_and_multiplier" in ASSUMED:
        start, multiplier = ASSUMED["demand_shortfall_from_and_multiplier"]
        shortfall[dates >= pd.Timestamp(start)] = multiplier

    cells = []
    for p in prods.itertuples():
        season = _season(fit, p, dates, holiday_mult)
        event_mult = np.ones(len(dates))
        for e in evs[evs["destination"] == p.destination].itertuples():
            event_mult[(dates >= e.starts_on) & (dates <= e.ends_on)] *= e.multiplier
        # The pricing rule sees expected seasonality only, never surprise events.
        noise = np.exp(rng.normal(0, ASSUMED["price_noise_sd"], len(dates)))
        price = p.ref_price * season ** ASSUMED["price_season_power"] * noise
        mean = (
            p.base
            * season
            * event_mult
            * shortfall
            * (1 + growth) ** years
            * (price / p.ref_price) ** p.elasticity
        )
        gamma = rng.gamma(shape_k, 1 / shape_k, len(dates))
        demand = rng.poisson(mean * gamma * shocks[p.destination][weeks])
        cells.append(
            pd.DataFrame(
                {
                    "product_key": p.product_key,
                    "travel_date": dates,
                    "true_mean": mean,
                    "true_demand": demand,
                    "price": price.round(0),
                    "capacity": p.capacity,
                    "season": season,
                    "event_mult": event_mult,
                }
            )
        )
    truth = pd.concat(cells, ignore_index=True)
    columns = ["product_key", "product_type", "destination", "origin", "supplier_id", "elasticity"]
    truth = truth.merge(prods[columns], on="product_key")

    # Requests: one per unit of demand, arriving at sampled lead times.
    idx = np.repeat(np.arange(len(truth)), truth["true_demand"].to_numpy())
    is_air = (truth["product_type"].to_numpy() == "air")[idx]
    u = rng.uniform(size=len(idx))
    air_lead = _lead_sampler(fit, ASSUMED["air_lead_time_scale_vs_hotel"])(u)
    lead = np.where(is_air, air_lead, _lead_sampler(fit, 1.0)(u))
    travel = truth["travel_date"].to_numpy()[idx]
    booked_at = travel - (lead * 86400e9).astype("timedelta64[ns]")
    order = np.lexsort((booked_at, idx))
    idx, lead, booked_at, is_air = idx[order], lead[order], booked_at[order], is_air[order]
    travel = travel[order]
    first = np.r_[0, np.flatnonzero(np.diff(idx)) + 1]
    rank = np.arange(len(idx)) - np.repeat(first, np.diff(np.r_[first, len(idx)]))
    accepted = rank < truth["capacity"].to_numpy()[idx]
    truth["sold"] = np.bincount(idx[accepted], minlength=len(truth))
    truth["sold_out"] = truth["sold"] >= truth["capacity"]

    agencies = rng.zipf(ASSUMED["agency_zipf_a"], len(idx)) % ASSUMED["agencies"]
    ids = pd.Series(np.arange(len(idx))).astype(str)
    price_req = truth["price"].to_numpy()[idx]
    searches = pd.DataFrame(
        {
            "search_id": ("S" + ids).to_numpy(),
            "searched_at": pd.to_datetime(booked_at).tz_localize("UTC"),
            "agency_id": ("AG" + pd.Series(agencies).astype(str)).to_numpy(),
            "product_type": truth["product_type"].to_numpy()[idx],
            "origin": truth["origin"].to_numpy()[idx],
            "destination": truth["destination"].to_numpy()[idx],
            "travel_date": travel,
            "units": 1,
            "available": accepted,
            "min_price": np.where(accepted, price_req, np.nan),
            "currency": "INR",
            "converted_booking_id": np.where(accepted, ("B" + ids).to_numpy(), None),
        }
    )

    # Bookings: accepted requests; cancellations from the fitted lead-time curve.
    acc = searches[accepted]
    n = len(acc)
    lead_b = lead[accepted]
    keys = truth["product_key"].to_numpy()[idx][accepted]
    refundable = rng.uniform(size=n) < ASSUMED["share_refundable"]
    air_scale = np.where(is_air[accepted], ASSUMED["air_cancel_rate_scale_vs_hotel"], 1.0)
    refund_scale = np.where(refundable, 1.0, ASSUMED["nonrefundable_cancel_scale"])
    cancel = rng.uniform(size=n) < cancel_prob(fit, lead_b) * air_scale * refund_scale
    no_show = ~cancel & (rng.uniform(size=n) < _value(fit, "no_show_rate"))
    booked_ts = acc["searched_at"].reset_index(drop=True)
    cancel_at = booked_ts + pd.to_timedelta(rng.uniform(size=n) * lead_b, unit="D")
    price_b = price_req[accepted]
    travel_b = pd.Series(travel[accepted])
    bookings = pd.DataFrame(
        {
            "booking_id": acc["converted_booking_id"].to_numpy(),
            "booked_at": booked_ts,
            "agency_id": acc["agency_id"].to_numpy(),
            "supplier_id": ("SUP-" + pd.Series(keys).str.split(":").str[0]).to_numpy(),
            "product_type": acc["product_type"].to_numpy(),
            "product_key": keys,
            "origin": acc["origin"].to_numpy(),
            "destination": acc["destination"].to_numpy(),
            "travel_date": travel_b,
            "nights": np.where(acc["product_type"].to_numpy() == "hotel", 1, None),
            "units": 1,
            "sell_price": price_b,
            "cost_price": (price_b * ASSUMED["free_sale_cost_share_of_price"]).round(0),
            "currency": "INR",
            "refundable": refundable,
            "cancel_deadline": (travel_b - pd.Timedelta(days=1)).dt.tz_localize("UTC"),
            "lot_id": None,
            "status": np.where(cancel, "cancelled", np.where(no_show, "no_show", "completed")),
            "cancelled_at": cancel_at.where(cancel),
        }
    )
    truth["cancelled"] = np.bincount(idx[accepted][cancel], minlength=len(truth))

    booked_np = pd.to_datetime(booked_at[accepted]).to_numpy()
    tables = {
        "searches": canonical.validate("searches", searches),
        "bookings": canonical.validate("bookings", bookings),
        "inventory_snapshots": canonical.validate(
            "inventory_snapshots", snapshots(truth, idx[accepted], booked_np)
        ),
        "supplier_terms": canonical.validate("supplier_terms", supplier_terms(prods)),
        "events": canonical.validate("events", evs.drop(columns="multiplier")),
        "truth": truth,
        "products": prods,
        "event_multipliers": evs[
            [
                "event_id",
                "kind",
                "destination",
                "starts_on",
                "ends_on",
                "announced_at",
                "multiplier",
            ]
        ],
    }
    return tables


def snapshots(truth: pd.DataFrame, cell: np.ndarray, booked: np.ndarray) -> pd.DataFrame:
    """Weekly (Monday) availability for travel dates 0-180 days ahead, per product and date."""
    horizon = ASSUMED["snapshot_weekday_and_horizon_days"][1]
    mondays = pd.date_range(START - pd.Timedelta(days=horizon), END, freq="W-MON").to_numpy()
    order = np.lexsort((booked, cell))
    cell, booked = cell[order], booked[order]
    cells = np.arange(len(truth))
    starts = np.searchsorted(cell, cells)
    ends = np.searchsorted(cell, cells, side="right")
    travel = truth["travel_date"].to_numpy()
    parts_i, parts_obs, parts_sold = [], [], []
    for i in cells:
        days = (travel[i] - mondays).astype("timedelta64[D]").astype(int)
        obs = mondays[(days >= 0) & (days <= horizon)]
        parts_i.append(np.full(len(obs), i))
        parts_obs.append(obs)
        parts_sold.append(np.searchsorted(booked[starts[i] : ends[i]], obs))
    i = np.concatenate(parts_i)
    t = truth.iloc[i]
    return pd.DataFrame(
        {
            "observed_at": pd.to_datetime(np.concatenate(parts_obs)).tz_localize("UTC"),
            "supplier_id": t["supplier_id"].to_numpy(),
            "product_type": t["product_type"].to_numpy(),
            "product_key": t["product_key"].to_numpy(),
            "destination": t["destination"].to_numpy(),
            "travel_date": t["travel_date"].to_numpy(),
            "units_available": t["capacity"].to_numpy() - np.concatenate(parts_sold),
            "price": t["price"].to_numpy(),
            "currency": "INR",
        }
    )


def supplier_terms(prods: pd.DataFrame) -> pd.DataFrame:
    """Quarterly offers per product: free sale plus the contract types that apply to it."""
    rows = []
    for p in prods.itertuples():
        hotel = p.product_type == "hotel"
        kinds = ["releasable_allotment", "guaranteed_block"] if hotel else ["air_series"]
        for q in pd.date_range(START, END, freq="QS"):
            base = {
                "quoted_at": (q - pd.Timedelta(days=120)).tz_localize("UTC"),
                "supplier_id": p.supplier_id,
                "product_type": p.product_type,
                "product_key": p.product_key,
                "valid_from": q,
                "valid_to": q + pd.offsets.QuarterEnd(0),
                "currency": "INR",
                "min_commit_units": 0,
                "payment_due_days": 0,
            }
            free_cost = round(p.ref_price * ASSUMED["free_sale_cost_share_of_price"])
            rows.append(
                base
                | {
                    "term_id": f"{p.product_key}-{q.date()}-free_sale",
                    "contract_type": "free_sale",
                    "unit_cost": free_cost,
                }
            )
            for kind in kinds:
                t = ASSUMED["terms"][kind]
                rows.append(
                    base
                    | {
                        "term_id": f"{p.product_key}-{q.date()}-{kind}",
                        "contract_type": kind,
                        "unit_cost": round(p.ref_price * t["cost_share"]),
                        "max_units": int(p.capacity),
                        "release_days_before": t["release_days_before"],
                        "refund_pct_after_release": t["refund_after_release"],
                    }
                )
    return pd.DataFrame(rows)


def assumptions_markdown(fit: dict, seed: int, tables: dict) -> str:
    truth = tables["truth"]
    lost = 1 - truth["sold"].sum() / truth["true_demand"].sum()
    cancelled = (tables["bookings"]["status"] == "cancelled").mean()
    return "\n".join(
        [
            "# Synthetic world: parameters and assumptions",
            "",
            "SYNTHETIC DATA. Generated by `ml/synth.py`; do not edit by hand. Prices in INR.",
            "",
            "## Fitted from real data (`ml/reports/eda.json`)",
            "",
            "| Parameter | Value |",
            "|---|---|",
            *[f"| {k} | `{json.dumps(v)}` |" for k, v in fit.items()],
            "",
            "## Assumed (no public source; change in `ml/synth.py` to test sensitivity)",
            "",
            "| Parameter | Value |",
            "|---|---|",
            *[f"| {k} | `{json.dumps(v)}` |" for k, v in ASSUMED.items()],
            "",
            "## Assumed for the engine only (not used to generate data)",
            "",
            "| Parameter | Value |",
            "|---|---|",
            f"| direct_contract | `{json.dumps(DIRECT_CONTRACT)}` |",
            "",
            (
                "A direct contract is a volume commitment with the hotel: `cost_share` x list price "
                "per unit, units below `min_take_share` of the commitment are paid even if unsold, "
                "no release, `pay_share_upfront` paid at signing. Used by `term_value` and "
                "`direct_contract_candidates` in `engine/service.py`."
            ),
            "",
            f"## Generated (seed {seed})",
            "",
            f"- Products: {truth['product_key'].nunique()}; travel {START.date()} to {END.date()}",
            f"- Demand units: {int(truth['true_demand'].sum())}; sold: {int(truth['sold'].sum())}",
            f"- Product-dates sold out: {truth['sold_out'].mean():.3f}",
            f"- Share of demand lost to sold-outs: {lost:.3f}",
            f"- Share of bookings cancelled: {cancelled:.3f}",
            "",
            "## Known simplifications",
            "",
            "- Each unit is one night or one seat; multi-night stays are not linked.",
            "- Cancellations do not return capacity before travel.",
            "- A product's price is fixed per travel date (no price path over the booking window).",
            "- Searches are booking-intent requests only; browsing searches are not simulated.",
            "",
        ]
    )


def main(seed: int = 0, profile: str = "base") -> None:
    tables = generate(seed, profile)
    folder = OUT / world_name(seed, profile)
    folder.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_parquet(folder / f"{name}.parquet", index=False)
    fit = fitted(json.loads(EDA.read_text()))
    params = {"seed": seed, "profile": profile, "assumed": effective(profile), "fitted": fit}
    (folder / "params.json").write_text(json.dumps(params, indent=2, default=str) + "\n")
    if seed == 0:
        name = "synthetic_assumptions.md" if profile == "base" else f"synthetic_{profile}.md"
        global ASSUMED
        saved, ASSUMED = ASSUMED, effective(profile)
        try:
            (REPORTS / name).write_text(assumptions_markdown(fit, seed, tables))
        finally:
            ASSUMED = saved


def _folder(world) -> Path:
    return OUT / (f"seed{world}" if isinstance(world, int) else str(world))


def load(world: int | str = 0, name: str = "truth") -> pd.DataFrame:
    """Read one table of a world: an int seed (base profile) or a world name like 'stress3'."""
    return pd.read_parquet(_folder(world) / f"{name}.parquet")


OVERRIDES: dict = {}  # set temporarily by sensitivity tests; merged into params()


def params(world: int | str = 0) -> dict:
    """Effective assumptions of a world (falls back to the base profile if not saved), with any
    temporary OVERRIDES applied (contract terms are merged per contract)."""
    path = _folder(world) / "params.json"
    out = json.loads(path.read_text())["assumed"] if path.exists() else effective("base")
    for key, value in OVERRIDES.items():
        if key == "terms":
            out["terms"] = {k: {**v, **value.get(k, {})} for k, v in out["terms"].items()}
        else:
            out[key] = value
    return out


def rng_seed(world: int | str) -> int:
    """Integer seed for a world, distinct per profile."""
    if isinstance(world, int):
        return world
    digits = "".join(ch for ch in world if ch.isdigit())
    return 10_000 + int(digits or 0)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 0, sys.argv[2] if len(sys.argv) > 2 else "base")
