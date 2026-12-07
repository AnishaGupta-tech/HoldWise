"""Decision backtest on REAL hotel demand (Portugal hotels, Antonio et al. 2019).

Run: uv run python -m engine.real_backtest

At past planning dates, each policy decides how many rooms per night to commit for each hotel and
travel week, 4 to 17 weeks ahead, using only what was known then:
  - demand ranges: LightGBM quantile forecasts of rooms sold, calibrated by conformal prediction
    per lead band (the chosen demand model, ml/reports/demand_hotel.md),
  - prices: the hotel's median nightly rate for the same nights one year earlier,
  - the release rule: rooms on the books at the release date grossed up by the usual share
    booked by then (both from the booking data).
Plans are scored against the rooms each hotel actually sold, with the release decision taken on
the rooms actually on the books at the release date.

ASSUMED (no public source): contract terms and costs (the base synthetic terms: allotment 0.84,
block 0.78 of reference price; free sale cost 0.88 of price) and that a block comes out of the
hotel's own capacity (the observed maximum rooms sold per night). Real data: demand, booking
pace, cancellations, nightly rates. Pricing is not optimised (no measured elasticity here).
"""

import json

import numpy as np
import pandas as pd

from engine import plan
from ml import bench, synth
from ml.data import external, hotel
from ml.tasks import demand

ORIGINS = pd.to_datetime(["2016-08-01", "2016-11-07", "2017-02-06", "2017-04-03"])
LEAD_MIN, WEEKS = 28, 13
ORDER = ["last_year_growth", "mean_forecast", "greedy", "newsvendor", "milp_cvar"]
TERMS = {k: synth.ASSUMED["terms"][k] for k in ("releasable_allotment", "guaranteed_block")}
FS_SHARE = synth.ASSUMED["free_sale_cost_share_of_price"]
SCENARIOS = 200
LGB = {"num_leaves": 15, "learning_rate": 0.05, "n_estimators": 300}
LAST_NIGHT = pd.Timestamp("2017-08-31")


def inputs():
    frame = hotel.load()
    nights = hotel.stay_nights(frame).rename(columns={"hotel": "series"})
    final = demand.finals(nights, (pd.Timestamp("2015-08-01"), LAST_NIGHT))
    rates = frame[frame["adr"].between(1, 1000) & (frame["nights"] > 0)]
    rate = rates.groupby(["hotel", "arrival_date"])["adr"].median()
    capacity = final.groupby("series")["y"].max()
    holidays = set(external.holiday_events("PT", range(2015, 2018))["starts_on"])
    return nights, final, rate, capacity, holidays


def forecast(nights, final, holidays, origin) -> pd.DataFrame:
    """Calibrated quantiles of rooms sold per hotel and night, 28-125 days ahead."""
    h_max = LEAD_MIN + 7 * WEEKS + 7
    known = final[final["night"] < origin]
    origins = pd.date_range("2015-09-05", origin, freq="7D")
    train = demand.panel(nights, known, holidays, origins, LEAD_MIN, h_max)
    train = train[train["night"] < origin].dropna(subset=["y"])
    test = demand.panel(nights, known, holidays, [origin], LEAD_MIN, h_max)
    _, p50, _ = demand.lightgbm(train, test, LGB)
    p10, p50, p90 = demand.conformal(demand.lightgbm, LGB, train, test, p50, by_horizon=True)
    return pd.DataFrame(
        {
            "series": test["series"].astype(str),
            "night": test["night"],
            "p10": p10,
            "p50": p50,
            "p90": p90,
        }
    )


def release_share(nights, origin, days: int) -> float:
    """Share of final rooms (stays before the origin) already booked `days` before the night."""
    past = nights[(nights["night"] < origin) & nights["cancel_date"].isna()]
    return float(((past["night"] - past["booking_date"]).dt.days > days).mean())


def lot_outcome(d, price, capacity, option, qty, unit_cost, keep) -> dict:
    """Incremental profit over free sale for demand `d` (n x 7) and rooms kept after the
    release decision `keep` (n x 7). Lot rooms come out of the hotel's own capacity."""
    fs_cost = FS_SHARE * price
    baseline = ((price - fs_cost) * np.minimum(d, capacity)).sum(axis=1)
    if option == "free_sale" or qty == 0:
        zeros = np.zeros(len(d))
        return {
            "profit": zeros,
            "held": zeros,
            "unsold": zeros,
            "missed": np.maximum(d - capacity, 0).sum(axis=1),
            "demand": d.sum(axis=1),
        }
    sold_lot = np.minimum(d, keep)
    sold_fs = np.minimum(d - sold_lot, np.maximum(capacity - keep, 0))
    unsold = keep - sold_lot
    refund = TERMS[option]["refund_after_release"]
    cost = unit_cost * keep - refund * unit_cost * unsold + fs_cost * sold_fs
    return {
        "profit": (price * (sold_lot + sold_fs) - cost).sum(axis=1) - baseline,
        "held": keep.sum(axis=1),
        "unsold": unsold.sum(axis=1),
        "missed": (d - sold_lot - sold_fs).sum(axis=1),
        "demand": d.sum(axis=1),
    }


def plan_origin(origin, nights, final, rate, capacity, holidays) -> dict:
    fc = forecast(nights, final, holidays, origin)
    first = origin + pd.Timedelta(days=LEAD_MIN)
    first += pd.Timedelta(days=(7 - first.day_of_week) % 7)
    weeks = [first + pd.Timedelta(weeks=w) for w in range(WEEKS)]
    by_night = final.set_index(["series", "night"])["y"]
    rows, price, q10, q50, q90, actual = [], [], [], [], [], []
    for name in sorted(fc["series"].unique()):
        mine = fc[fc["series"] == name].set_index("night")
        for week in weeks:
            days = pd.date_range(week, periods=7)
            if days[-1] > LAST_NIGHT:
                continue
            part = mine.reindex(days)
            ly = rate.loc[name].reindex(days - pd.Timedelta(days=364))
            ref = (
                float(np.nanmedian(ly.to_numpy()))
                if ly.notna().any()
                else float(rate.loc[name].median())
            )
            rows.append(
                {
                    "lot_id": f"{name}-{week.date()}",
                    "hotel": name,
                    "destination": name,
                    "week": week,
                    "capacity": int(capacity[name]),
                    "ref_price": ref,
                }
            )
            price.append(np.where(ly.notna(), ly.to_numpy(), ref))
            q10.append(part["p10"].to_numpy())
            q50.append(part["p50"].to_numpy())
            q90.append(part["p90"].to_numpy())
            actual.append(by_night.reindex([(name, d) for d in days]).fillna(0).to_numpy())
    lots = plan.Lots(
        pd.DataFrame(rows), np.array(price), np.array(q10), np.array(q50), np.array(q90)
    )
    scen = plan.scenarios(lots, n=SCENARIOS, seed=int(origin.strftime("%Y%m%d")) % 10_000)
    shares = {
        o: release_share(nights, origin, t["release_days_before"])
        for o, t in TERMS.items()
        if t["release_days_before"] is not None
    }
    cands, profits = [], []
    for i, lot in enumerate(lots.table.itertuples()):
        need = max(1.0, float(lots.p50[i].mean()))
        for option, terms in TERMS.items():
            release = plan.release_date(option, lot.week, TERMS)
            if release is not None and release <= origin:
                continue
            cost = terms["cost_share"] * lot.ref_price
            for level in plan.QTY_LEVELS:
                qty = max(1, round(level * need))
                if option in shares:
                    early = np.random.default_rng(i).binomial(
                        scen[:, i, :].astype(int), shares[option]
                    )
                    keep = np.minimum(qty, np.ceil(early / shares[option]))
                else:
                    keep = np.full(scen[:, i, :].shape, float(qty))
                out = lot_outcome(
                    scen[:, i, :], lots.price[i], lot.capacity, option, qty, cost, keep
                )
                cands.append(
                    {
                        "lot": i,
                        "lot_id": lot.lot_id,
                        "option": option,
                        "qty": qty,
                        "level": level,
                        "multiplier": 1.0,
                        "unit_cost": cost,
                        "capital": cost * qty * 7 * terms["pay_share_upfront"],
                        "expected_profit": float(out["profit"].mean()),
                    }
                )
                profits.append(out["profit"])
    cands, profits = pd.DataFrame(cands), np.array(profits)
    budget = 0.3 * cands[cands["level"] == 1.0].groupby("lot")["capital"].min().sum()
    limit = 0.05 * budget
    picks = {
        "mean_forecast": plan.policy_mean_forecast(cands, lots, budget),
        "greedy": plan.policy_greedy(cands, budget),
        "newsvendor": plan.policy_newsvendor(cands, budget),
        "milp_cvar": plan.optimise(cands, profits, budget, limit, time_limit=60),
    }
    # Last year plus growth: last year's rooms sold for the same week, on the block.
    targets = {}
    for i, lot in enumerate(lots.table.itertuples()):
        days = pd.date_range(lot.week - pd.Timedelta(weeks=52), periods=7)
        target = float(by_night.reindex([(lot.hotel, d) for d in days]).mean())
        pool = cands[(cands["lot"] == i) & (cands["option"] == "guaranteed_block")]
        if not pool.empty and not np.isnan(target):
            targets[(pool["qty"] - target).abs().idxmin()] = target
    picks["last_year_growth"] = plan._fill(
        sorted(targets, key=lambda k: -targets[k]), cands, budget
    )
    return {
        "lots": lots,
        "cands": cands,
        "profits": profits,
        "budget": budget,
        "limit": limit,
        "picks": picks,
        "actual": np.array(actual),
        "shares": shares,
    }


def realised(p, chosen, nights) -> dict:
    """Score a plan on the rooms actually sold; releases use rooms actually on the books."""
    lots, cands = p["lots"], p["cands"]
    picked = {int(cands.loc[i, "lot"]): i for i in chosen}
    totals = dict.fromkeys(("profit", "held", "unsold", "missed", "demand"), 0.0)
    as_hotel = nights.rename(columns={"series": "hotel"})
    for i, lot in enumerate(lots.table.itertuples()):
        if picked and i not in picked:
            continue
        d = p["actual"][i][None, :]
        if i in picked:
            row = cands.loc[picked[i]]
            option, qty = row["option"], int(row["qty"])
            release = plan.release_date(option, lot.week, TERMS)
            if release is None:
                keep = np.full(d.shape, float(qty))
            else:
                books = hotel.rooms_sold(as_hotel, release)
                books = books[books["hotel"] == lot.hotel].set_index("night")["rooms"]
                early = books.reindex(pd.date_range(lot.week, periods=7)).fillna(0).to_numpy()
                keep = np.minimum(qty, np.ceil(early / p["shares"][option]))[None, :]
            out = lot_outcome(d, lots.price[i], lot.capacity, option, qty, row["unit_cost"], keep)
        else:
            continue
        for key in totals:
            totals[key] += float(out[key][0])
    return totals


def run() -> dict:
    nights, final, rate, capacity, holidays = inputs()
    rows = []
    for origin in ORIGINS:
        p = plan_origin(origin, nights, final, rate, capacity, holidays)
        inside = (p["actual"] >= p["lots"].p10) & (p["actual"] <= p["lots"].p90)
        for name in ORDER:
            chosen = p["picks"][name]
            planned = p["profits"][chosen].sum(axis=0) if chosen else np.zeros(SCENARIOS)
            for hotel_name in sorted(p["lots"].table["hotel"].unique()):
                lots_here = set(np.flatnonzero(p["lots"].table["hotel"] == hotel_name))
                mine = [c for c in chosen if int(p["cands"].loc[c, "lot"]) in lots_here]
                result = (
                    realised(p, mine, nights)
                    if mine
                    else dict.fromkeys(("profit", "held", "unsold", "missed", "demand"), 0.0)
                )
                rows.append(
                    {
                        "model": name,
                        "origin": str(origin.date()),
                        "series": hotel_name,
                        "realised_profit": result["profit"],
                        "unsold_share": result["unsold"] / max(result["held"], 1),
                        "capital_hotel": float(p["cands"].loc[mine, "capital"].sum())
                        if mine
                        else 0.0,
                        "budget_plan": p["budget"],
                        "planned_expected_profit_plan": float(planned.mean()),
                        "planned_cvar95_loss_plan": plan.cvar_loss(planned),
                        "forecast_coverage_p10_p90": float(
                            inside[(p["lots"].table["hotel"] == hotel_name).to_numpy()].mean()
                        ),
                    }
                )
        print(f"real backtest: origin {origin.date()} done", flush=True)
    scores = pd.DataFrame(rows)
    unit = ["origin", "series"]
    overall = {}
    for name in ORDER:
        part = scores[scores["model"] == name]
        per_plan = part.groupby("origin")["realised_profit"].sum()
        overall[name] = {
            "mean": float(part["realised_profit"].mean()),
            "sd_across_units": float(part["realised_profit"].std(ddof=1)),
            "realised_profit_per_plan_eur": float(per_plan.mean()),
            "plans_losing_money": int((per_plan < 0).sum()),
            "unsold_share_of_rooms_held": float(part["unsold_share"].mean()),
            "capital_per_plan_eur": float(part.groupby("origin")["capital_hotel"].sum().mean()),
        }
    coverage = scores.drop_duplicates(["origin", "series"])["forecast_coverage_p10_p90"]
    return {
        "task": "allocation_real_hotels",
        "synthetic": False,
        "deciding_metric": "realised incremental profit over free sale (EUR) per planning date "
        "and hotel, on rooms actually sold (contract terms ASSUMED)",
        "unit_of_comparison": unit,
        "origins": [str(o.date()) for o in ORIGINS],
        "assumed_terms": {
            "contracts": TERMS,
            "free_sale_cost_share_of_price": FS_SHARE,
            "block_comes_out_of_hotel_capacity": True,
            "capacity": "observed maximum rooms sold per night",
        },
        "planning_forecast_coverage_p10_p90": float(coverage.mean()),
        "overall": overall,
        "by_unit": rows,
        "seconds": {},
        "decision": bench.choose(scores, "realised_profit", unit, ORDER, higher_is_better=True),
    }


LIMITS = [
    (
        "Contract terms, costs and the free-sale margin are ASSUMED; only demand, booking pace, "
        "cancellations and rates are real. Profit levels move with the assumed terms."
    ),
    (
        "Two hotels and four planning dates (8 units): intervals on any difference are wide; no "
        "claim beyond the table is made."
    ),
    (
        "Prices are last year's median nightly rates; pricing is not optimised because no "
        "elasticity was measured on real data."
    ),
    (
        "The hotels' true capacity is not in the data; the observed maximum rooms sold per night is "
        "used. Rooms sold are themselves capped by that capacity."
    ),
    "Nothing here is TBO data.",
]


def main() -> None:
    report = run()
    d, o = report["decision"], report["overall"]
    c = o[d["chosen"]]
    reason = (
        f"`{d['chosen']}` is chosen by the rule (highest realised profit: `{d['best']}`). It "
        f"realised EUR {c['realised_profit_per_plan_eur']:,.0f} per plan over free sale on EUR "
        f"{c['capital_per_plan_eur']:,.0f} capital; plans losing money: "
        f"{c['plans_losing_money']} of {len(report['origins'])}. Realised per plan (EUR): "
        + ", ".join(f"{m} {o[m]['realised_profit_per_plan_eur']:,.0f}" for m in ORDER)
        + f". Planning forecast p10-p90 coverage of actual rooms sold: "
        f"{report['planning_forecast_coverage_p10_p90']:.1%}."
    )
    text = bench.note(
        "allocation_real_hotels",
        "On real demand, does the buying plan earn more than free sale, and which policy does "
        "best? This is the only decision evidence not produced by our own simulator.",
        "REAL DATA: Portugal hotel bookings (two hotels), planning dates Aug 2016 to Apr 2017, "
        "13 travel weeks each starting 4 weeks ahead; scored on rooms actually sold. ASSUMED: "
        "contract terms and costs, free-sale cost share, block taken from the hotel's capacity.",
        "Realised incremental profit over free sale (EUR) per planning date and hotel (higher is "
        "better).",
        report,
        reason,
        LIMITS,
    )
    bench.write(
        "allocation_real_hotels",
        report,
        text.replace("ml/tasks/allocation_real_hotels.py", "engine/real_backtest.py"),
    )
    bench.index()
    print(json.dumps({"overall": o, "decision": {k: d[k] for k in ("best", "chosen")}}, indent=1))


if __name__ == "__main__":
    main()
