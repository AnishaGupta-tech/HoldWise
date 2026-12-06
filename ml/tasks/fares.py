"""Fare movement comparison: what will this flight's fare be 7 search days from now?

Run: uv run python -m ml.tasks.fares [us|expedia]

Each row is one flight (US: route and departure date, cheapest fare; Expedia: one non-stop
itinerary, `legId`) on one search date. Target: the same flight's fare on the search date 7 days
later. A row enters training only once that later fare has been observed (target known before
the origin). Monthly origins by search date; the first tunes LightGBM and is not scored.
"""

import json
import sys

import numpy as np
import pandas as pd

from ml import bench
from ml.data import aviation

ORDER = ["last_price", "lightgbm"]
STEP = 7
GRID = [
    {"num_leaves": 31, "learning_rate": 0.05, "n_estimators": 300},
    {"num_leaves": 63, "learning_rate": 0.05, "n_estimators": 500},
    {"num_leaves": 127, "learning_rate": 0.03, "n_estimators": 800},
]


def rows(kind: str) -> tuple[pd.DataFrame, list[str], pd.DatetimeIndex]:
    if kind == "us":
        frame = aviation.load_us_daily_min().rename(columns={"min_fare": "fare"})
        key = ["route", "departure_date"]
        extra = ["offers"]
        origins = pd.date_range("2026-05-01", "2026-09-01", freq="MS")
    else:
        frame = aviation.load_expedia_legs()
        key = ["leg_id"]
        extra = ["offers", "seats_remaining", "basic_economy"]
        origins = pd.date_range("2022-06-01", "2022-09-01", freq="MS")
    base = frame[[*key, "search_date", "fare"]]
    later = base.assign(search_date=base["search_date"] - pd.Timedelta(days=STEP))
    earlier = base.assign(search_date=base["search_date"] + pd.Timedelta(days=STEP))
    on = [*key, "search_date"]
    frame = frame.merge(later.rename(columns={"fare": "y"}), on=on, how="left")
    frame = frame.merge(earlier.rename(columns={"fare": "fare_prev"}), on=on, how="left")
    frame = frame.dropna(subset=["y"]).reset_index(drop=True)
    frame["change_7d"] = np.log(frame["fare"] / frame["fare_prev"])
    frame["dow_departure"] = frame["departure_date"].dt.day_of_week
    frame["dow_search"] = frame["search_date"].dt.day_of_week
    frame["route"] = frame["route"].astype("category")
    for column in extra:
        frame[column] = frame[column].astype(float)
    features = [
        "route",
        "days_before",
        "dow_departure",
        "dow_search",
        "fare",
        "change_7d",
        "fare_vs_route",
        *extra,
    ]
    return frame, features, origins


def add_route_level(train: pd.DataFrame, test: pd.DataFrame) -> None:
    """Fare relative to the route's median fare, with the median taken from training rows only."""
    level = train.groupby("route", observed=True)["fare"].median()
    for frame in (train, test):
        frame["fare_vs_route"] = np.log(frame["fare"] / frame["route"].map(level).astype(float))


def last_price(train, test):
    """No change, with the spread of past 7-day moves at the same weekly days-before bucket."""
    ratio = np.log(train["y"] / train["fare"])
    bucket = train["days_before"] // 7
    lo = ratio.groupby(bucket).quantile(0.1)
    hi = ratio.groupby(bucket).quantile(0.9)
    tb = test["days_before"] // 7
    fare = test["fare"].to_numpy()
    low = fare * np.exp(tb.map(lo).fillna(ratio.quantile(0.1)).to_numpy())
    high = fare * np.exp(tb.map(hi).fillna(ratio.quantile(0.9)).to_numpy())
    return low, fare, high


def lightgbm(train, test, features, params):
    """Quantiles of the log ratio (later fare / today's fare), turned back into fares."""
    import lightgbm as lgb

    target = np.log(train["y"] / train["fare"])
    out = []
    for q in bench.QUANTILES:
        model = lgb.LGBMRegressor(
            objective="quantile", alpha=q, random_state=0, verbose=-1, **params
        )
        model.fit(train[features], target)
        out.append(test["fare"].to_numpy() * np.exp(model.predict(test[features])))
    return np.sort(np.vstack(out), axis=0)


def run(kind: str) -> dict:
    frame, features, origins = rows(kind)
    end = frame["search_date"].max()
    tuned, seconds, scored = {}, {}, []
    for i, origin in enumerate(origins):
        train = frame[frame["search_date"] + pd.Timedelta(days=STEP) < origin].copy()
        window_end = min(origin + pd.DateOffset(months=1), end)
        test = frame[(frame["search_date"] >= origin) & (frame["search_date"] < window_end)]
        test = test.copy()
        add_route_level(train, test)
        if i == 0:
            losses = []
            for params in GRID:
                p = lightgbm(train, test, features, params)
                losses.append(float(bench.quantile_scores(test["y"], *p)["pinball"].mean()))
            tuned = {"chosen": GRID[int(np.argmin(losses))], "grid_pinball": losses}
            continue
        preds = {}
        with bench.timer(seconds, "last_price"):
            preds["last_price"] = last_price(train, test)
        with bench.timer(seconds, "lightgbm"):
            preds["lightgbm"] = lightgbm(train, test, features, tuned["chosen"])
        days = pd.cut(test["days_before"], [0, 14, 30, 60, 120, 181]).astype(str).to_numpy()
        for model, (p10, p50, p90) in preds.items():
            s = pd.DataFrame(bench.quantile_scores(test["y"], p10, p50, p90))
            s["model"], s["fold"] = model, str(origin.date())
            s["route"] = test["route"].astype(str).to_numpy()
            s["days_bucket"] = days
            if "seats_remaining" in test:
                seats = pd.cut(test["seats_remaining"], [-1, 0, 3, 6, 10])
                s["seats"] = seats.astype(str).to_numpy()
            scored.append(s)
        print(f"fares {kind}: scored origin {origin.date()}", flush=True)
    scores = pd.concat(scored, ignore_index=True)
    unit = ["fold", "route"]
    segments = ["days_bucket", *(["seats"] if "seats" in scores else [])]

    def by(segment):
        return {
            m: {
                str(k): float(v)
                for k, v in scores[scores["model"] == m].groupby(segment)["pinball"].mean().items()
            }
            for m in ORDER
        }

    return {
        "task": f"fares_{kind}",
        "synthetic": False,
        "licence_note": "Research and education use only."
        if kind == "us"
        else "Declared CC BY 4.0; collected from Expedia by the uploader.",
        "deciding_metric": "mean pinball loss over p10, p50, p90 of the fare 7 days later (USD)",
        "unit_of_comparison": unit,
        "tuning_fold": str(origins[0].date()),
        "folds_scored": [str(o.date()) for o in origins[1:]],
        "rows_scored": int(len(scores) / len(ORDER)),
        "tuning": tuned,
        "features": features,
        "overall": {
            m: bench.summarise(scores[scores["model"] == m], "pinball", unit) for m in ORDER
        },
        "by_segment": {seg: by(seg) for seg in segments},
        "seconds": seconds,
        "decision": bench.choose(scores, "pinball", unit, ORDER),
    }


DATA = {
    "us": "Airfare time machine, US, 50 routes; cheapest fare per route, departure and search "
    "date; searches Mar-Sep 2026 (research and education use only). Origins Jun-Sep 2026 "
    "scored; May 2026 used for tuning only.",
    "expedia": "Expedia flight prices, searches Apr-Oct 2022: a fixed 10% hash sample of "
    "non-stop itineraries (`legId`), each followed across search dates, with seats remaining "
    "as displayed (capped near 10). Origins Jul-Sep 2022 scored; Jun 2022 used for tuning only.",
}
LIMITS = [
    (
        "US routes only. India fares (EaseMyTrip) give one snapshot per flight, so they cannot show "
        "how the same flight's fare moves."
    ),
    (
        "Flights that leave the search results within 7 days (sold out or withdrawn) have no target "
        "and are not scored."
    ),
    "One three-point tuning grid for LightGBM; last price has nothing to tune.",
]


def main(kind: str = "us") -> None:
    report = run(kind)
    d, o = report["decision"], report["overall"]
    gap = o["last_price"]["mean"] / o["lightgbm"]["mean"] - 1
    reason = (
        f"`{d['best']}` had the lower pinball loss. Last price is {gap:+.1%} against LightGBM. "
        f"Chosen under the rule: `{d['chosen']}`."
    )
    text = bench.note(
        f"fares_{kind}",
        "What will this flight's fare be a week from now, as a range? This drives "
        "buy-now-or-wait for air series and group blocks.",
        DATA[kind],
        "Mean pinball loss over p10, p50, p90 of the fare 7 days later, per fold and route.",
        report,
        reason,
        LIMITS,
    )
    bench.write(f"fares_{kind}", report, text.replace(f"fares_{kind}.py", "fares.py"))
    print(json.dumps({"overall": o, "chosen": d["chosen"]}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "us")
