"""Planning context from uploaded canonical tables (the Data hub's rebuild).

`build(bookings, supplier_terms, snapshots)` turns validated canonical tables
(contracts/schema.md) into the same planning context the synthetic world uses, so every
ModelEngine function works on uploaded data:
  - demand: LightGBM quantile forecasts of net units per product and night, 28-125 days ahead,
    calibrated by conformal prediction per lead band (the chosen demand model),
  - prices: each product's median sell price per unit-night over the last 365 days,
  - capacity: the largest units available in `inventory_snapshots` if uploaded, else the
    largest units sold on one night,
  - contracts: the latest uploaded `supplier_terms` valid for each week; without them nothing is
    bought and the verdict is "cannot recommend",
  - release rule: the share of final bookings made before the release date, from the bookings.
ASSUMED for uploads: the whole unit cost is paid at signing (the contract table has no upfront
share), and free sale costs FREE_SALE_COST_SHARE of the sell price.
"""

import numpy as np
import pandas as pd

from engine import plan
from ml.tasks import demand

LEAD_MIN, WEEKS, SCENARIOS = 28, 13, 200
FREE_SALE_COST_SHARE = 0.88
LGB = {"num_leaves": 15, "learning_rate": 0.05, "n_estimators": 300}


def nights_from_bookings(bookings: pd.DataFrame) -> pd.DataFrame:
    """One row per unit and night stayed: series (product_key), night, booking_date, cancel_date."""
    nights = bookings["nights"].fillna(1).astype(int).clip(lower=1).to_numpy()
    units = bookings["units"].fillna(1).astype(int).clip(lower=1).to_numpy()
    idx = np.repeat(np.arange(len(bookings)), nights * units)
    offset = (
        np.concatenate([np.repeat(np.arange(n), u) for n, u in zip(nights, units, strict=True)])
        if len(bookings)
        else np.array([], dtype=int)
    )
    cancelled = (bookings["status"].to_numpy() == "cancelled")[idx]
    cancel_at = pd.to_datetime(bookings["cancelled_at"]).dt.tz_localize(None).to_numpy()[idx]
    return pd.DataFrame(
        {
            "series": bookings["product_key"].to_numpy()[idx],
            "night": bookings["travel_date"].to_numpy()[idx]
            + pd.to_timedelta(offset, unit="D").to_numpy(),
            "booking_date": bookings["booked_at"].dt.tz_localize(None).to_numpy()[idx],
            "cancel_date": np.where(cancelled, cancel_at, np.datetime64("NaT")),
        }
    )


def night_prices(bookings: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """Per product and night before `as_of`: units sold (not cancelled) and the average rate
    paid per unit-night, with the elasticity estimator's columns (log_q, log_p, month, dow,
    holiday = 0, trend). Nights at the product's highest observed sales are dropped as sold out."""
    kept = bookings[bookings["status"] != "cancelled"]
    nights = kept["nights"].fillna(1).astype(int).clip(lower=1).to_numpy()
    units = kept["units"].fillna(1).astype(int).clip(lower=1).to_numpy()
    rate = kept["sell_price"].astype(float).to_numpy() / (nights * units)
    idx = np.repeat(np.arange(len(kept)), nights)
    offset = np.concatenate([np.arange(n) for n in nights]) if len(kept) else np.array([], int)
    frame = pd.DataFrame(
        {
            "product_key": kept["product_key"].to_numpy()[idx],
            "travel_date": kept["travel_date"].to_numpy()[idx]
            + pd.to_timedelta(offset, unit="D").to_numpy(),
            "units": units[idx],
            "rate": rate[idx],
        }
    )
    frame = frame[(frame["travel_date"] < as_of) & (frame["rate"] > 0)]
    frame["paid"] = frame["rate"] * frame["units"]
    out = frame.groupby(["product_key", "travel_date"], as_index=False)[["units", "paid"]].sum()
    out = out[out["units"] < out.groupby("product_key")["units"].transform("max")]
    out["log_q"] = np.log(out["units"])
    out["log_p"] = np.log(out["paid"] / out["units"])
    out["month"] = out["travel_date"].dt.month
    out["dow"] = out["travel_date"].dt.day_of_week
    out["holiday"] = 0
    out["trend"] = (out["travel_date"] - out["travel_date"].min()).dt.days / 365.25
    return out.reset_index(drop=True)


def _terms_for(terms: pd.DataFrame | None, product: str, week: pd.Timestamp) -> dict:
    if terms is None or terms.empty:
        return {}
    valid = terms[
        (terms["product_key"] == product)
        & (terms["valid_from"] <= week)
        & (terms["valid_to"] >= week)
        & (terms["contract_type"] != "free_sale")
    ].sort_values("quoted_at")
    out = {}
    for row in valid.to_dict("records"):
        release = row.get("release_days_before")
        refund = row.get("refund_pct_after_release")
        out[row["contract_type"]] = {
            "unit_cost": float(row["unit_cost"]),
            "release_days_before": None if release is None or pd.isna(release) else int(release),
            "refund_after_release": 0.0 if refund is None or pd.isna(refund) else float(refund),
            "pay_share_upfront": 1.0,
        }
    return out


def build(
    bookings: pd.DataFrame,
    supplier_terms: pd.DataFrame | None = None,
    snapshots: pd.DataFrame | None = None,
) -> dict:
    """Planning context for uploaded data (see the module docstring)."""
    nights = nights_from_bookings(bookings)
    as_of = bookings["booked_at"].max().tz_localize(None).normalize() + pd.Timedelta(days=1)
    span = (nights["night"].min().normalize(), as_of - pd.Timedelta(days=1))
    final = demand.finals(nights[nights["night"] < as_of], span)
    final = final[final["night"] < as_of]
    h_max = LEAD_MIN + 7 * WEEKS + 7
    origins = pd.date_range(span[0] + pd.Timedelta(days=35), as_of, freq="7D")
    train = demand.panel(nights, final, set(), origins, LEAD_MIN, h_max)
    train = train[train["night"] < as_of].dropna(subset=["y"])
    test = demand.panel(nights, final, set(), [as_of], LEAD_MIN, h_max)
    _, p50, _ = demand.lightgbm(train, test, LGB)
    p10, p50, p90 = demand.conformal(demand.lightgbm, LGB, train, test, p50, by_horizon=True)
    fc = pd.DataFrame(
        {
            "series": test["series"].astype(str),
            "night": test["night"],
            "p10": p10,
            "p50": p50,
            "p90": p90,
        }
    )

    info = bookings.groupby("product_key").agg(
        product_type=("product_type", "first"), destination=("destination", "first")
    )
    unit_nights = (bookings["nights"].fillna(1) * bookings["units"].fillna(1)).clip(lower=1)
    rated = bookings.assign(rate=bookings["sell_price"] / unit_nights)
    rated = rated[rated["travel_date"] >= as_of - pd.Timedelta(days=365)]
    rate = rated.groupby("product_key")["rate"].median()
    capacity = final.groupby("series")["y"].max()
    if snapshots is not None and not snapshots.empty:
        capacity = snapshots.groupby("product_key")["units_available"].max().combine_first(capacity)
    first = as_of + pd.Timedelta(days=LEAD_MIN)
    first += pd.Timedelta(days=(7 - first.day_of_week) % 7)
    weeks = [first + pd.Timedelta(weeks=w) for w in range(WEEKS)]
    rows, price, q10, q50, q90, contracts = [], [], [], [], [], {}
    for product in sorted(fc["series"].unique()):
        mine = fc[fc["series"] == product].set_index("night")
        for week in weeks:
            part = mine.reindex(pd.date_range(week, periods=7))
            lot_id = f"{product.replace(':', '-')}-{week.date()}"  # unique per product
            rows.append(
                {
                    "lot_id": lot_id,
                    "product_key": product,
                    "product_type": info.loc[product, "product_type"],
                    "destination": info.loc[product, "destination"],
                    "week": week,
                    "capacity": int(capacity.get(product, 1)),
                    "keep": 1.0,
                    "elasticity_est": np.nan,
                }
            )
            price.append(np.full(7, float(rate.get(product, np.nan))))
            q10.append(part["p10"].to_numpy())
            q50.append(part["p50"].to_numpy())
            q90.append(part["p90"].to_numpy())
            contracts[lot_id] = _terms_for(supplier_terms, product, week)
    lots = plan.Lots(
        pd.DataFrame(rows), np.array(price), np.array(q10), np.array(q50), np.array(q90)
    )
    scen = plan.scenarios(lots, n=SCENARIOS, seed=0)
    past = nights[(nights["night"] < as_of) & nights["cancel_date"].isna()]
    lead = (past["night"] - past["booking_date"]).dt.days.to_numpy()

    def release_share(product_type: str, days: int) -> float:
        return float(max((lead > days).mean(), 1e-3)) if len(lead) else 1.0

    cands, profits = [], []
    for i, lot in enumerate(lots.table.itertuples()):
        need = max(1.0, float(np.nanmean(lots.p50[i])))
        for option, t in contracts[lot.lot_id].items():
            days = t["release_days_before"]
            if days is not None and lot.week - pd.Timedelta(days=days) <= as_of:
                continue
            share = None if days is None else release_share(lot.product_type, days)
            for level in plan.QTY_LEVELS:
                qty = max(1, round(level * need))
                out = plan.lot_profit(
                    scen[:, i, :],
                    lots.price[i],
                    lot.capacity,
                    -1.0,
                    option,
                    qty,
                    1.0,
                    t["unit_cost"],
                    share,
                    np.random.default_rng(i),
                    t,
                    FREE_SALE_COST_SHARE,
                )
                cands.append(
                    {
                        "lot": i,
                        "lot_id": lot.lot_id,
                        "option": option,
                        "qty": qty,
                        "level": level,
                        "multiplier": 1.0,
                        "unit_cost": t["unit_cost"],
                        "capital": t["unit_cost"] * qty * 7 * t["pay_share_upfront"],
                        "expected_profit": float(out["profit"].mean()),
                    }
                )
                profits.append(out["profit"])
    columns = [
        "lot",
        "lot_id",
        "option",
        "qty",
        "level",
        "multiplier",
        "unit_cost",
        "capital",
        "expected_profit",
    ]
    cands = pd.DataFrame(cands, columns=columns)
    profits = np.array(profits).reshape(len(cands), SCENARIOS)
    reasons = []
    if supplier_terms is None or supplier_terms.empty:
        reasons.append("no supplier_terms uploaded: contracts cannot be priced")
    elif cands.empty:
        reasons.append("no uploaded contract is valid and still signable for the planned weeks")
    if cands.empty:
        budget, limit, picks = 0.0, 0.0, []
    else:
        budget = 0.3 * cands[cands["level"] == 1.0].groupby("lot")["capital"].min().sum()
        limit = 0.05 * budget
        picks = plan.optimise(cands, profits, budget, limit, time_limit=60)
    return {
        "source": "uploaded",
        "as_of": as_of,
        "lots": lots,
        "scen": scen,
        "cands": cands,
        "profits": profits,
        "budget": budget,
        "limit": limit,
        "picks": picks,
        "terms_by_lot": contracts,
        "fs_share": FREE_SALE_COST_SHARE,
        "release_share": release_share,
        "nights": nights,
        "panels": (train, test),
        "verdict": "cannot recommend" if reasons else "ready",
        "reasons": reasons,
    }
