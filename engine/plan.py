"""Buying plan at one planning date: lots, demand scenarios, candidates, policies, optimiser.

SYNTHETIC world only (ml/synth.py). Money in INR. One lot = one product for one travel week
(7 nights or 7 departures); one unit = one room-night or one seat.

Pipeline at planning date `origin`, using only information known then:
  1. Forecast nightly requests per (product type, destination, origin airport) with LightGBM
     quantile regression (ml/reports/demand_*.md). Searches carry a destination, not
     a hotel, and include refused requests, so they are not capped by sold-outs.
  2. Split to products by each product's share of bookings on nights that did not sell out, net
     off cancellations at the product's historical rate, and calibrate the product ranges by
     conformal prediction on recent finished nights.
  3. Draw correlated scenarios: a shared destination-week factor plus product-night noise.
  4. For every lot, evaluate candidates (contract x quantity x price) on the same scenarios, as
     incremental profit over free sale, with the release rule applied in each scenario.
  5. Choose a portfolio with a policy; the last one is the CVaR-limited optimiser.
"""

import json
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import optimize, sparse, stats

from ml import synth
from ml.tasks import demand

LEAD_MIN, WEEKS = 28, 13
QTY_LEVELS = (0.25, 0.5, 0.75, 1.0, 1.25)
PRICE_LEVELS = (0.95, 1.0, 1.05)
SCENARIOS = 200
ALPHA = 0.05  # CVaR at 95%
LGB_PARAMS = {"num_leaves": 15, "learning_rate": 0.05, "n_estimators": 300}  # tuned in demand
ASSUMED = {
    "destination_week_factor_weight": 0.5,
    "lot_units_are_on_top_of_free_sale_capacity": True,
    "free_sale_cost_share_of_price": synth.ASSUMED["free_sale_cost_share_of_price"],
}
OPTIONS = {"hotel": ["releasable_allotment", "guaranteed_block"], "air": ["air_series"]}


@dataclass
class Lots:
    table: pd.DataFrame  # one row per lot
    price: np.ndarray  # lots x 7: base price per night
    p10: np.ndarray  # lots x 7: net demand quantiles per night
    p50: np.ndarray
    p90: np.ndarray


def _series_key(frame: pd.DataFrame) -> pd.Series:
    return frame["product_type"] + "|" + frame["destination"] + "|" + frame["origin"].fillna("")


def _holidays(seed: int) -> set:
    events = synth.load(seed, "events")
    return set(events.loc[events["kind"] == "public_holiday", "starts_on"])


def _product_rows(frame, lo, mid, hi, shares) -> pd.DataFrame:
    """Series-level quantiles split to products by share and net of cancellations."""
    out = pd.DataFrame(
        {
            "series": frame["series"].astype(str).to_numpy(),
            "night": frame["night"].to_numpy(),
            "lead": frame["lead"].to_numpy(),
            "lo": lo,
            "mid": mid,
            "hi": hi,
        }
    ).merge(shares, on="series")
    factor = out["share"] * out["keep"]
    for column in ("lo", "mid", "hi"):
        out[column] = out[column] * factor
    return out


def demand_panels(seed: int, origin: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The planner's demand training panel (weekly origins up to `origin`, finished nights
    only) and its forecast panel at `origin`: requests per series (product type, destination,
    origin airport) and night, with the demand task's features known at each origin."""
    searches = synth.load(seed, "searches")
    nights = pd.DataFrame(
        {
            "series": _series_key(searches),
            "night": searches["travel_date"],
            "booking_date": searches["searched_at"].dt.tz_localize(None),
            "cancel_date": pd.NaT,
        }
    )
    holidays = _holidays(seed)
    final = demand.finals(nights[nights["night"] < origin], (synth.START, origin))
    final = final[final["night"] < origin]
    h_max = LEAD_MIN + 7 * WEEKS + 7
    train_origins = pd.date_range(synth.START + pd.Timedelta(days=35), origin, freq="7D")
    train = demand.panel(nights, final, holidays, train_origins, LEAD_MIN, h_max)
    train = train[train["night"] < origin].dropna(subset=["y"])
    test = demand.panel(nights, final, holidays, [origin], LEAD_MIN, h_max)
    return train, test


def _forecast_products(seed: int, origin: pd.Timestamp) -> pd.DataFrame:
    """Net demand quantiles per product and night, calibrated at the product level.

    Requests are forecast per series (product type, destination, origin airport) with LightGBM
    quantile regression and split to products. The split adds product and cancellation noise
    that series-level ranges do not contain, so the ranges are calibrated where the decision is
    made: conformal prediction on the last CAL_DAYS of finished nights, scoring each product's
    split forecast against its net bookings on nights that did not sell out (relative scores,
    one adjustment per two-week lead band).
    """
    train, test = demand_panels(seed, origin)
    shares = _shares_and_keep(seed, origin)

    _, p50, _ = demand.lightgbm(train, test, LGB_PARAMS)
    cutoff = origin - pd.Timedelta(days=demand.CAL_DAYS)
    proper, cal = train[train["night"] <= cutoff], train[train["night"] > cutoff]
    lo_t, _, hi_t = demand.lightgbm(proper, test, LGB_PARAMS)
    lo_c, mid_c, hi_c = demand.lightgbm(proper, cal, LGB_PARAMS)

    calib = _product_rows(cal, lo_c, mid_c, hi_c, shares)
    truth = synth.load(seed, "truth")
    open_nights = truth.loc[~truth["sold_out"], ["product_key", "travel_date"]]
    bookings = synth.load(seed, "bookings")
    net = (
        bookings[bookings["status"] != "cancelled"]
        .groupby(["product_key", "travel_date"])
        .size()
        .rename("y")
    )
    calib = calib.merge(
        open_nights, left_on=["product_key", "night"], right_on=["product_key", "travel_date"]
    )
    calib["y"] = (
        net.reindex(pd.MultiIndex.from_frame(calib[["product_key", "night"]])).fillna(0).to_numpy()
    )
    score = np.maximum(calib["lo"] - calib["y"], calib["y"] - calib["hi"]) / calib["mid"].clip(1)
    overall = demand._conformal_quantile(score.to_numpy())
    bands = score.groupby((calib["lead"] // 14).to_numpy()).apply(
        lambda s: demand._conformal_quantile(s.to_numpy())
    )

    out = _product_rows(test, lo_t, p50, hi_t, shares)
    adjust = (out["lead"] // 14).map(bands).fillna(overall).to_numpy() * out["mid"].clip(1)
    stacked = np.sort(
        np.clip(np.vstack([out["lo"] - adjust, out["mid"], out["hi"] + adjust]), 0, None), axis=0
    )
    out["p10"], out["p50"], out["p90"] = stacked
    return out[["product_key", "night", "keep", "p10", "p50", "p90"]]


def _shares_and_keep(seed: int, origin: pd.Timestamp) -> pd.DataFrame:
    truth = synth.load(seed, "truth")
    past = truth[truth["travel_date"] < origin]
    open_nights = past[~past["sold_out"]].copy()
    open_nights["series"] = _series_key(open_nights)
    sold = open_nights.groupby(["series", "product_key"])["sold"].sum()
    share = (sold / sold.groupby(level="series").transform("sum")).rename("share")
    bookings = synth.load(seed, "bookings")
    past_b = bookings[bookings["travel_date"] < origin]
    cancelled = past_b.groupby("product_key")["status"].apply(lambda s: (s == "cancelled").mean())
    return share.reset_index().merge((1 - cancelled).rename("keep").reset_index())


def _elasticities(seed: int, origin: pd.Timestamp) -> pd.Series:
    """Log-log regression with calendar controls (chosen in ml/reports/elasticity_synthetic.md),
    fitted on nights that did not sell out, where sales equal demand."""
    from ml.tasks import elasticity

    truth = synth.load(seed, "truth")
    past = truth[(truth["travel_date"] < origin) & ~truth["sold_out"]].copy()
    near = np.zeros(len(past), bool)
    for day in _holidays(seed):
        near |= (past["travel_date"] - day).abs().dt.days.to_numpy() <= 2
    past["holiday"] = near.astype(int)
    past["month"] = past["travel_date"].dt.month
    past["dow"] = past["travel_date"].dt.day_of_week
    past["trend"] = (past["travel_date"] - past["travel_date"].min()).dt.days / 365.25
    past["log_q"] = np.log1p(past["sold"])
    past["log_p"] = np.log(past["price"])
    estimates = {k: elasticity.loglog_controls(g) for k, g in past.groupby("product_key")}
    return pd.Series(estimates).clip(-3, -0.1)


def release_shares(seed: int, origin: pd.Timestamp) -> dict:
    """Share of eventual net bookings already made R days before travel, per releasable contract."""
    bookings = synth.load(seed, "bookings")
    past = bookings[(bookings["travel_date"] < origin) & (bookings["status"] != "cancelled")]
    lead = (past["travel_date"] - past["booked_at"].dt.tz_localize(None)).dt.days
    out = {}
    for option, terms in synth.params(seed)["terms"].items():
        if terms["release_days_before"] is None:
            continue
        kind = "air" if option == "air_series" else "hotel"
        out[option] = float(
            (lead[past["product_type"] == kind] > terms["release_days_before"]).mean()
        )
    return out


def release_share(seed, origin: pd.Timestamp, product_type: str, days: int) -> float:
    """Share of eventual net bookings already made `days` before travel (any release date)."""
    bookings = synth.load(seed, "bookings")
    past = bookings[
        (bookings["travel_date"] < origin)
        & (bookings["status"] != "cancelled")
        & (bookings["product_type"] == product_type)
    ]
    lead = (past["travel_date"] - past["booked_at"].dt.tz_localize(None)).dt.days
    return float((lead > days).mean())


def lot_weeks(origin: pd.Timestamp) -> list[pd.Timestamp]:
    first = origin + pd.Timedelta(days=LEAD_MIN)
    first += pd.Timedelta(days=(7 - first.day_of_week) % 7)  # next Monday
    return [first + pd.Timedelta(weeks=w) for w in range(WEEKS)]


def build_lots(seed: int, origin: pd.Timestamp) -> Lots:
    fc = _forecast_products(seed, origin)
    products = synth.load(seed, "products").set_index("product_key")
    truth = synth.load(seed, "truth").set_index(["product_key", "travel_date"])
    elasticities = _elasticities(seed, origin)
    rows, price, q10, q50, q90 = [], [], [], [], []
    for product in products.index:
        mine = fc[fc["product_key"] == product].set_index("night")
        for week in lot_weeks(origin):
            nights = pd.date_range(week, periods=7)
            part = mine.reindex(nights)
            p = products.loc[product]
            rows.append(
                {
                    "lot_id": f"{product.split(':')[0]}-{week.date()}",
                    "product_key": product,
                    "product_type": p["product_type"],
                    "destination": p["destination"],
                    "week": week,
                    "capacity": int(p["capacity"]),
                    "keep": float(part["keep"].iloc[0]),
                    "elasticity_est": float(elasticities[product]),
                }
            )
            price.append(truth.loc[[(product, n) for n in nights], "price"].to_numpy())
            q10.append(part["p10"].to_numpy())
            q50.append(part["p50"].to_numpy())
            q90.append(part["p90"].to_numpy())
    return Lots(pd.DataFrame(rows), np.array(price), np.array(q10), np.array(q50), np.array(q90))


def event_impacts(
    seed: int, origin: pd.Timestamp, kinds: tuple[str, ...] = ("disruption",)
) -> pd.DataFrame:
    """Past events of `kinds` that ended before `origin`, with `demand_ratio`: requests per day
    during the event relative to the 28 days either side (below 1 = demand fell)."""
    events = synth.load(seed, "events")
    past = events[events["kind"].isin(kinds) & (events["ends_on"] < origin)].copy()
    searches = synth.load(seed, "searches")
    daily = searches.groupby(["destination", "travel_date"]).size()
    ratios = []
    for e in past.itertuples():
        during = daily.loc[e.destination].loc[e.starts_on : e.ends_on].mean()
        around = pd.concat(
            [
                daily.loc[e.destination].loc[
                    e.starts_on - pd.Timedelta(days=28) : e.starts_on - pd.Timedelta(days=1)
                ],
                daily.loc[e.destination].loc[
                    e.ends_on + pd.Timedelta(days=1) : e.ends_on + pd.Timedelta(days=28)
                ],
            ]
        ).mean()
        ratios.append(during / around)
    past["demand_ratio"] = ratios
    return past


def disruption_risk(seed: int, origin: pd.Timestamp) -> dict:
    """Weekly chance of a disruption per destination and its typical severity, from past events.

    Chance: disruption-days per destination-year before the origin, divided into weeks.
    Severity: requests during each past disruption relative to the 28 days either side.
    """
    events = synth.load(seed, "events")
    past = event_impacts(seed, origin)
    ratios = past["demand_ratio"].tolist()
    years = (origin - synth.START).days / 365.25
    days = (past["ends_on"] - past["starts_on"]).dt.days + 1
    per_destination = days.groupby(past["destination"]).sum() / years
    destinations = events["destination"].dropna().unique()
    # Share of days disrupted, used as the chance that a given week is hit.
    weekly = {d: float(min(0.5, per_destination.get(d, 0) / 365.25)) for d in destinations}
    return {"weekly_probability": weekly, "severity_samples": ratios or [1.0]}


def scenarios(lots: Lots, n: int = SCENARIOS, seed: int = 0, risk: dict | None = None):
    """Net demand scenarios (n x lots x 7) from the forecast quantiles, with a shared factor per
    destination and week so one shock hits every lot there together, plus disruption draws
    (from `disruption_risk`) that cut a whole destination-week."""
    rng = np.random.default_rng(synth.rng_seed(seed))
    w = ASSUMED["destination_week_factor_weight"]
    groups = lots.table["destination"] + "|" + lots.table["week"].astype(str)
    codes, uniques = pd.factorize(groups)
    common = rng.standard_normal((n, len(uniques)))[:, codes][:, :, None]
    z = np.sqrt(w) * common + np.sqrt(1 - w) * rng.standard_normal((n, len(lots.table), 7))
    k = stats.norm.ppf(0.9)
    up = lots.p50 + z / k * (lots.p90 - lots.p50)
    down = lots.p50 + z / k * (lots.p50 - lots.p10)
    out = np.clip(np.where(z > 0, up, down), 0, None)
    if risk is not None:
        chance = lots.table["destination"].map(risk["weekly_probability"]).fillna(0).to_numpy()
        hit_group = rng.uniform(size=(n, len(uniques)))
        severity = rng.choice(risk["severity_samples"], size=(n, len(uniques)))
        hit = hit_group[:, codes] < chance
        out = out * np.where(hit, severity[:, codes], 1.0)[:, :, None]
    return np.round(out)


def lot_profit(
    demand_nights: np.ndarray,
    price: np.ndarray,
    capacity: int,
    elasticity: float,
    option: str,
    qty: int,
    multiplier: float,
    unit_cost: float,
    release_share: float | None,
    rng: np.random.Generator,
    terms: dict | None = None,
    fs_share: float | None = None,
) -> dict[str, np.ndarray]:
    """Incremental profit over free sale per scenario (n x 7 net demand at the base price).

    Free sale: up to `capacity` units per night at a cost of a fixed share of price. A lot adds
    `qty` guaranteed units per night at `unit_cost`. Releasable contracts return units at the
    release date when bookings so far, grossed up by the usual share booked by then, point to
    less need; unsold units kept past the release date get `refund_after_release`. A
    "direct_contract" pays `unit_cost` on the units sold from it, and at least on
    `min_take_share` of `qty` (synth.DIRECT_CONTRACT, ASSUMED), with no release.
    `terms` (this contract's terms) and `fs_share` come from the world being planned
    (synth.params); without them the base assumptions are used.
    """
    share = ASSUMED["free_sale_cost_share_of_price"] if fs_share is None else fs_share
    fs_cost = share * price
    baseline = ((price - fs_cost) * np.minimum(demand_nights, capacity)).sum(axis=1)
    d = np.round(demand_nights * multiplier**elasticity)
    if option == "free_sale" or qty == 0:
        sold_fs = np.minimum(d, capacity)
        profit = ((price * multiplier - fs_cost) * sold_fs).sum(axis=1)
        zeros = np.zeros(len(d))
        return {
            "profit": profit - baseline,
            "held": zeros,
            "unsold": zeros,
            "missed": (d - sold_fs).sum(axis=1),
            "demand": d.sum(axis=1),
        }
    if option == "direct_contract":  # committed volume, minimum take paid even if unsold
        terms = {**synth.DIRECT_CONTRACT, **(terms or {})}
        sold_lot = np.minimum(d, qty)
        sold_fs = np.minimum(d - sold_lot, capacity)
        paid = np.maximum(sold_lot, np.ceil(terms["min_take_share"] * qty))
        revenue = price * multiplier * (sold_lot + sold_fs)
        cost = unit_cost * paid + fs_cost * sold_fs
        return {
            "profit": (revenue - cost).sum(axis=1) - baseline,
            "held": paid.sum(axis=1),
            "unsold": (paid - sold_lot).sum(axis=1),
            "missed": (d - sold_lot - sold_fs).sum(axis=1),
            "demand": d.sum(axis=1),
        }
    terms = terms or synth.ASSUMED["terms"][option]
    if terms["release_days_before"] is None:
        keep = np.full(d.shape, float(qty))
    else:
        early = rng.binomial(d.astype(int), release_share)
        keep = np.minimum(qty, np.ceil(early / release_share))
    sold_lot = np.minimum(d, keep)
    sold_fs = np.minimum(d - sold_lot, capacity)
    unsold = keep - sold_lot
    revenue = price * multiplier * (sold_lot + sold_fs)
    cost = unit_cost * keep - terms["refund_after_release"] * unit_cost * unsold + fs_cost * sold_fs
    return {
        "profit": (revenue - cost).sum(axis=1) - baseline,
        "held": keep.sum(axis=1),
        "unsold": unsold.sum(axis=1),
        "missed": (d - sold_lot - sold_fs).sum(axis=1),
        "demand": d.sum(axis=1),
    }


def release_date(
    option: str, week: pd.Timestamp, all_terms: dict | None = None
) -> pd.Timestamp | None:
    """Date by which unsold units of a releasable contract must be returned (None if none)."""
    terms = (all_terms or synth.ASSUMED["terms"]).get(option)
    if not terms or terms["release_days_before"] is None:
        return None
    return week - pd.Timedelta(days=terms["release_days_before"])


def contract_possible(
    option: str, week: pd.Timestamp, origin: pd.Timestamp, all_terms: dict | None = None
) -> bool:
    """A releasable contract can only be signed while its release date is still ahead."""
    release = release_date(option, week, all_terms)
    return release is None or release > origin


def unit_costs(seed: int, lots: Lots) -> dict[tuple[str, str], float]:
    terms = synth.load(seed, "supplier_terms")
    out = {}
    for lot in lots.table.itertuples():
        valid = terms[
            (terms["product_key"] == lot.product_key)
            & (terms["valid_from"] <= lot.week)
            & (terms["valid_to"] >= lot.week)
        ]
        for row in valid.itertuples():
            out[(lot.lot_id, row.contract_type)] = float(row.unit_cost)
    return out


def candidates(
    seed: int, origin: pd.Timestamp, lots: Lots, scen: np.ndarray, cost_factor: float = 1.0
):
    """Every (lot, contract, quantity, price) option with its scenario profits and capital.
    `cost_factor` scales contract unit costs, for sensitivity tests."""
    costs = {key: value * cost_factor for key, value in unit_costs(seed, lots).items()}
    release = release_shares(seed, origin)
    world = synth.params(seed)
    all_terms, fs_share = world["terms"], world["free_sale_cost_share_of_price"]
    rows, profits = [], []
    for i, lot in enumerate(lots.table.itertuples()):
        mean_need = max(1.0, float(lots.p50[i].mean()))
        for option in OPTIONS[lot.product_type]:
            if not contract_possible(option, lot.week, origin, all_terms):
                continue
            upfront = all_terms[option]["pay_share_upfront"]
            cost = costs[(lot.lot_id, option)]
            for level in QTY_LEVELS:
                qty = max(1, round(level * mean_need))
                for m in PRICE_LEVELS:
                    rng = np.random.default_rng(i)  # same release draws for every option of a lot
                    out = lot_profit(
                        scen[:, i, :],
                        lots.price[i],
                        lot.capacity,
                        lot.elasticity_est,
                        option,
                        qty,
                        m,
                        cost,
                        release.get(option),
                        rng,
                        all_terms[option],
                        fs_share,
                    )
                    rows.append(
                        {
                            "lot": i,
                            "lot_id": lot.lot_id,
                            "option": option,
                            "qty": qty,
                            "level": level,
                            "multiplier": m,
                            "unit_cost": cost,
                            "capital": cost * qty * 7 * upfront,
                            "expected_profit": float(out["profit"].mean()),
                        }
                    )
                    profits.append(out["profit"])
    return pd.DataFrame(rows), np.array(profits)


def cvar_loss(profit: np.ndarray, alpha: float = ALPHA) -> float:
    """Average loss in the worst alpha share of scenarios (loss = -incremental profit)."""
    loss = np.sort(-np.asarray(profit))[::-1]
    return float(loss[: max(1, int(np.ceil(alpha * len(loss))))].mean())


def optimise(
    cands: pd.DataFrame,
    profits: np.ndarray,
    budget: float,
    risk_limit: float | None,
    time_limit: float = 120,
    return_info: bool = False,
):
    """Mixed-integer optimiser (HiGHS via scipy.optimize.milp): maximise expected incremental
    profit with at most one candidate per lot, capital within budget and, when `risk_limit` is
    set, CVaR95 of portfolio loss within it (Rockafellar-Uryasev linearisation).

    With `return_info`, also returns the solver status: when the time limit is reached the best
    plan found so far is returned and `cut_short` is True, never silently.
    """
    k, s = profits.shape
    n_lots = int(cands["lot"].max()) + 1
    width = k + 1 + s  # x (binary), eta (free), u (>= 0)
    c = np.concatenate([-profits.mean(axis=1), [0.0], np.zeros(s)])
    one_per_lot = sparse.csr_matrix(
        (np.ones(k), (cands["lot"].to_numpy(), np.arange(k))), shape=(n_lots, width)
    )
    budget_row = sparse.csr_matrix(
        np.concatenate([cands["capital"].to_numpy(), [0.0], np.zeros(s)])
    )
    blocks, lower, upper = (
        [one_per_lot, budget_row],
        [np.zeros(n_lots), [0.0]],
        [np.ones(n_lots), [budget]],
    )
    if risk_limit is not None:
        tail = sparse.hstack(
            [sparse.csr_matrix(-profits.T), -np.ones((s, 1)), -sparse.eye(s)]
        ).tocsr()
        cvar_row = sparse.csr_matrix(
            np.concatenate([np.zeros(k), [1.0], np.full(s, 1 / (ALPHA * s))])
        )
        blocks += [tail, cvar_row]
        lower += [np.full(s, -np.inf), [-np.inf]]
        upper += [np.zeros(s), [risk_limit]]
    result = optimize.milp(
        c,
        constraints=optimize.LinearConstraint(
            sparse.vstack(blocks).tocsr(), np.concatenate(lower), np.concatenate(upper)
        ),
        integrality=np.concatenate([np.ones(k), [0], np.zeros(s)]),
        bounds=optimize.Bounds(
            np.concatenate([np.zeros(k), [-np.inf], np.zeros(s)]),
            np.concatenate([np.ones(k), [np.inf], np.full(s, np.inf)]),
        ),
        options={"time_limit": time_limit, "mip_rel_gap": 0.005},
    )
    picks = [] if result.x is None else [int(i) for i in np.flatnonzero(result.x[:k] > 0.5)]
    if not return_info:
        return picks
    info = {
        "status": {0: "optimal", 1: "time limit reached: best plan found so far"}.get(
            result.status, str(result.message)
        ),
        "cut_short": result.status == 1,
        "mip_gap": None if getattr(result, "mip_gap", None) is None else float(result.mip_gap),
        "time_limit_seconds": time_limit,
    }
    return picks, info


def _fill(order, cands: pd.DataFrame, budget: float) -> list[int]:
    used, spent, chosen = set(), 0.0, []
    for idx in order:
        row = cands.loc[idx]
        if row["lot"] in used or spent + row["capital"] > budget:
            continue
        used.add(row["lot"])
        spent += row["capital"]
        chosen.append(int(idx))
    return chosen


def _cheapest_contract(cands: pd.DataFrame) -> pd.DataFrame:
    """Per lot, the contract with the lowest unit cost."""
    lowest = cands.groupby("lot")["unit_cost"].transform("min")
    return cands[cands["unit_cost"] == lowest]


def policy_mean_forecast(cands, lots, budget):
    """Buy the mean forecast on the cheapest contract at list price; biggest lots first."""
    pool = _cheapest_contract(cands)
    pool = pool[(pool["level"] == 1.0) & (pool["multiplier"] == 1.0)]
    size = pool["lot"].map(dict(enumerate(lots.p50.sum(axis=1))))
    return _fill(size.sort_values(ascending=False).index, cands, budget)


def policy_last_year(cands, lots, budget, seed):
    """Buy last year's sales for the same week (52 weeks earlier) grown at the fitted rate and
    netted for cancellations, on the cheapest contract at list price; biggest lots first."""
    truth = synth.load(seed, "truth").set_index(["product_key", "travel_date"])["sold"]
    fit = synth.fitted(json.loads(synth.EDA.read_text()))
    growth = next(v for k, v in fit.items() if k.startswith("annual_growth"))
    pool = _cheapest_contract(cands)
    pool = pool[pool["multiplier"] == 1.0]
    picks = {}
    for lot in lots.table.itertuples():
        nights = pd.date_range(lot.week - pd.Timedelta(weeks=52), periods=7)
        target = truth.reindex([(lot.product_key, n) for n in nights]).mean()
        target *= (1 + growth) * lot.keep
        options = pool[pool["lot"] == lot.Index]
        if options.empty:  # no contract still possible: stays on free sale
            continue
        picks[(options["qty"] - target).abs().idxmin()] = target
    order = sorted(picks, key=lambda idx: -picks[idx])
    return _fill(order, cands, budget)


def policy_greedy(cands, budget):
    """Best expected profit per rupee of capital first, one candidate per lot."""
    pool = cands[cands["expected_profit"] > 0]
    order = (pool["expected_profit"] / pool["capital"]).sort_values(ascending=False).index
    return _fill(order, cands, budget)


def policy_newsvendor(cands, budget):
    """Each lot alone: its best candidate by expected profit (the newsvendor quantity searched
    over the grid, with contract and price). Lots are then kept by profit per rupee within
    the budget."""
    pool = cands[cands["expected_profit"] > 0]
    best = pool.loc[pool.groupby("lot")["expected_profit"].idxmax()]
    order = (best["expected_profit"] / best["capital"]).sort_values(ascending=False).index
    return _fill(order, cands, budget)
