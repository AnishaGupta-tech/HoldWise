"""Air demand on real data: monthly passengers per Indian domestic route (DGCA), 1-6 months ahead.

Run: uv run --group chronos python -m ml.tasks.air_demand   (task key: demand_air)

Data: DGCA city-pair traffic parsed by Vonter (docs/SOURCES.md D6), the 40 busiest directed
routes. Months missing from the source (May 2021, May 2024) are gaps, not zeros: they are never
targets, and the univariate model sees them interpolated. No public air dataset we found has both
demand and seats per flight except the Expedia fares (seats remaining only, capped at 10), so air
demand is forecast at route-month level here.

Rolling origins every three months from Jul 2023 (after the 2020-21 collapse); the first origin
tunes LightGBM and is not scored. Inputs at an origin: passengers for months before it only.
"""

import json

import numpy as np
import pandas as pd

from ml import bench, pipeline
from ml.data import aviation

ROUTES = 40
HORIZON = 6
ORIGINS = pd.date_range("2023-07-01", "2026-04-01", freq="3MS")
ORDER = [
    "seasonal_naive",
    "ets",
    "lightgbm",
    "lightgbm_cqr",
    "catboost",
    "catboost_cqr",
    "chronos2",
]
CAT_GRID = [{"depth": 4}, {"depth": 6}, {"depth": 8}]
FEATURES = ["route", "horizon", "month_of_year", "ly", "ly2", "recent_level", "recent_vs_ly"]
GRID = [
    {"num_leaves": 15, "learning_rate": 0.05, "n_estimators": 300},
    {"num_leaves": 31, "learning_rate": 0.05, "n_estimators": 500},
    {"num_leaves": 7, "learning_rate": 0.05, "n_estimators": 300},
]
CAL_MONTHS = 6


def load() -> pd.DataFrame:
    routes = aviation.load_domestic_routes()
    routes["route"] = routes["origin"] + "-" + routes["destination"]
    top = routes.groupby("route")["passengers"].sum().nlargest(ROUTES).index
    return routes[routes["route"].isin(top)][["route", "month", "passengers"]].reset_index(
        drop=True
    )


def panel(series: pd.DataFrame, origins) -> pd.DataFrame:
    """One row per (origin, route, target month 1-6 ahead), features known at the origin."""
    value = series.set_index(["route", "month"])["passengers"]
    names = sorted(series["route"].unique())
    rows = []
    for origin in origins:
        past = series[series["month"] < origin]
        recent = past[past["month"] >= origin - pd.DateOffset(months=3)]
        level = recent.groupby("route")["passengers"].mean()
        before = past[
            (past["month"] >= origin - pd.DateOffset(months=15))
            & (past["month"] < origin - pd.DateOffset(months=12))
        ]
        level_ly = before.groupby("route")["passengers"].mean()
        for h in range(1, HORIZON + 1):
            frame = pd.DataFrame({"route": names})
            frame["origin"] = origin
            frame["month"] = origin + pd.DateOffset(months=h - 1)
            frame["horizon"] = h
            frame["recent_level"] = frame["route"].map(level)
            frame["recent_vs_ly"] = frame["route"].map(level / level_ly)
            rows.append(frame)
    out = pd.concat(rows, ignore_index=True)

    def lag(months):
        key = pd.MultiIndex.from_arrays([out["route"], out["month"] - pd.DateOffset(months=months)])
        return value.reindex(key).to_numpy()

    out["ly"], out["ly2"] = lag(12), lag(24)
    out["y"] = value.reindex(pd.MultiIndex.from_frame(out[["route", "month"]])).to_numpy()
    out["month_of_year"] = out["month"].dt.month
    out["route"] = out["route"].astype("category")
    return out


def _sorted(p10, p50, p90):
    stacked = np.sort(np.clip(np.vstack([p10, p50, p90]).astype(float), 0, None), axis=0)
    return stacked[0], stacked[1], stacked[2]


def seasonal_naive(train, test):
    """Same month last year; range from the rule's past log errors."""
    hist = train.dropna(subset=["ly", "y"])
    ratio = np.log(hist["y"] / hist["ly"])
    base = test["ly"].to_numpy()
    return _sorted(base * np.exp(ratio.quantile(0.1)), base, base * np.exp(ratio.quantile(0.9)))


def ets(series, origin, test):
    from statsforecast import StatsForecast
    from statsforecast.models import AutoETS

    past = series[series["month"] < origin]
    full = []
    for route, part in past.groupby("route"):
        months = pd.date_range(part["month"].min(), origin - pd.DateOffset(months=1), freq="MS")
        values = part.set_index("month")["passengers"].reindex(months).interpolate().bfill()
        full.append(pd.DataFrame({"unique_id": route, "ds": months, "y": values.to_numpy()}))
    model = StatsForecast(models=[AutoETS(season_length=12)], freq="MS", n_jobs=1)
    fc = model.forecast(df=pd.concat(full), h=HORIZON, level=[80])
    fc = (fc.reset_index() if "unique_id" not in fc.columns else fc).set_index(["unique_id", "ds"])
    key = pd.MultiIndex.from_arrays([test["route"].astype(str), test["month"]])
    cols = ("AutoETS-lo-80", "AutoETS", "AutoETS-hi-80")
    return _sorted(*(fc[c].reindex(key).to_numpy() for c in cols))


def lightgbm(train, test, params):
    """Quantiles of log(passengers / recent 3-month level), turned back into passengers."""
    import lightgbm as lgb

    target = np.log(train["y"] / train["recent_level"])
    preds = []
    for q in bench.QUANTILES:
        model = lgb.LGBMRegressor(
            objective="quantile",
            alpha=q,
            random_state=0,
            verbose=-1,
            min_child_samples=10,
            **params,
        )
        model.fit(train[FEATURES], target)
        preds.append(test["recent_level"].to_numpy() * np.exp(model.predict(test[FEATURES])))
    return _sorted(*preds)


def catboost(train, test, params):
    """Quantiles of log(passengers / recent level) with CatBoost (MultiQuantile)."""
    from catboost import CatBoostRegressor

    model = CatBoostRegressor(
        loss_function="MultiQuantile:alpha=0.1,0.5,0.9",
        iterations=500,
        learning_rate=0.05,
        random_seed=0,
        allow_writing_files=False,
        verbose=False,
        cat_features=["route"],
        **params,
    )

    def prepare(frame):
        return frame[FEATURES].assign(route=frame["route"].astype(str))

    model.fit(prepare(train), np.log(train["y"] / train["recent_level"]))
    out = test["recent_level"].to_numpy()[:, None] * np.exp(model.predict(prepare(test)))
    return _sorted(out[:, 0], out[:, 1], out[:, 2])


def calibrated(fn, train, test, params, p50):
    """Conformalised quantile regression: refit on months older than the last CAL_MONTHS of
    known targets, widen p10/p90 by the conformal quantile of the misses on those months."""
    from ml.tasks import demand

    cutoff = train["month"].max() - pd.DateOffset(months=CAL_MONTHS)
    proper, cal = train[train["month"] <= cutoff], train[train["month"] > cutoff]
    lo_c, _, hi_c = fn(proper, cal, params)
    lo, _, hi = fn(proper, test, params)
    y = cal["y"].to_numpy()
    adjust = demand._conformal_quantile(np.maximum(lo_c - y, y - hi_c))
    return _sorted(lo - adjust, p50, hi + adjust)


def _chronos_monthly(series, origins) -> dict:
    """Zero-shot Chronos-2 forecasts per origin. Runs in a separate process: PyTorch and
    LightGBM each load OpenMP, and together they crash on macOS."""
    from chronos import Chronos2Pipeline

    pipe = Chronos2Pipeline.from_pretrained("amazon/chronos-2", device_map="cpu")
    out = {}
    for origin in origins:
        past = series[series["month"] < origin]
        full = []
        for route, part in past.groupby("route"):
            months = pd.date_range(part["month"].min(), origin - pd.DateOffset(months=1), freq="MS")
            values = part.set_index("month")["passengers"].reindex(months).interpolate().bfill()
            full.append(pd.DataFrame({"id": route, "ds": months, "target": values.to_numpy()}))
        out[origin] = pipe.predict_df(
            pd.concat(full),
            prediction_length=HORIZON,
            quantile_levels=[0.1, 0.5, 0.9],
            id_column="id",
            timestamp_column="ds",
            target="target",
        )
    return out


def chronos_all(series, origins) -> dict | None:
    from ml.tasks import demand

    if not demand.has_chronos():
        return None
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=1, mp_context=context) as pool:
        return pool.submit(_chronos_monthly, series, list(origins)).result()


def _chronos_lookup(fc, test):
    fc = fc.set_index(["id", "ds"])
    key = pd.MultiIndex.from_arrays([test["route"].astype(str), test["month"]])
    return _sorted(*(fc[q].reindex(key).to_numpy() for q in ("0.1", "0.5", "0.9")))


def run() -> dict:
    series = load()
    train_origins = pd.date_range("2017-04-01", ORIGINS[-1], freq="MS")
    full = panel(series, train_origins)
    chronos = chronos_all(series, ORIGINS[1:])
    tuned, seconds, scored = {}, {}, []
    for i, origin in enumerate(ORIGINS):
        # Training rows: targets in months before the origin (known then).
        train = full[full["month"] < origin].dropna(subset=["y", "recent_level"])
        # The target is log(passengers / recent level): undefined for zero months, which are
        # left out of training (they stay as gaps in the history).
        train = train[(train["y"] > 0) & (train["recent_level"] > 0)]
        test = full[full["origin"] == origin].dropna(subset=["y", "ly", "recent_level"])
        if i == 0:
            losses = [
                float(bench.quantile_scores(test["y"], *lightgbm(train, test, p))["pinball"].mean())
                for p in GRID
            ]
            cat_losses = [
                float(bench.quantile_scores(test["y"], *catboost(train, test, p))["pinball"].mean())
                for p in CAT_GRID
            ]
            tuned = {
                "chosen": GRID[int(np.argmin(losses))],
                "grid_pinball": losses,
                "catboost": CAT_GRID[int(np.argmin(cat_losses))],
                "catboost_grid_pinball": cat_losses,
            }
            continue
        preds = {}
        with bench.timer(seconds, "seasonal_naive"):
            preds["seasonal_naive"] = seasonal_naive(train, test)
        with bench.timer(seconds, "ets"):
            preds["ets"] = ets(series, origin, test)
        with bench.timer(seconds, "lightgbm"):
            preds["lightgbm"] = lightgbm(train, test, tuned["chosen"])
        with bench.timer(seconds, "lightgbm_cqr"):
            preds["lightgbm_cqr"] = calibrated(
                lightgbm, train, test, tuned["chosen"], preds["lightgbm"][1]
            )
        with bench.timer(seconds, "catboost"):
            preds["catboost"] = catboost(train, test, tuned["catboost"])
        with bench.timer(seconds, "catboost_cqr"):
            preds["catboost_cqr"] = calibrated(
                catboost, train, test, tuned["catboost"], preds["catboost"][1]
            )
        if chronos is not None:
            preds["chronos2"] = _chronos_lookup(chronos[origin], test)
        for model, (p10, p50, p90) in preds.items():
            s = pd.DataFrame(bench.quantile_scores(test["y"], p10, p50, p90))
            s["model"], s["fold"] = model, str(origin.date())
            s["route"] = test["route"].astype(str).to_numpy()
            s["horizon"] = test["horizon"].to_numpy()
            scored.append(s)
        print(f"air demand: scored origin {origin.date()}", flush=True)
    scores = pd.concat(scored, ignore_index=True)
    # Passenger pinball is dominated by the largest routes; scale by each route's mean actual so
    # every route counts equally.
    scores["pinball_scaled"] = scores["pinball"] / scores.groupby("route")["actual"].transform(
        "mean"
    )
    unit = ["fold", "route"]
    order = [m for m in ORDER if m in set(scores["model"])]
    overall = {}
    for m in order:
        part = scores[scores["model"] == m]
        overall[m] = bench.summarise(part, "pinball_scaled", unit)
        overall[m]["pinball_passengers"] = float(part["pinball"].mean())

    def by(column, metric):
        return {
            m: {
                str(k): float(v)
                for k, v in scores[scores["model"] == m].groupby(column)[metric].mean().items()
            }
            for m in order
        }

    return {
        "task": "demand_air",
        "synthetic": False,
        "deciding_metric": "mean pinball loss over p10, p50, p90, scaled by each route's mean "
        "monthly passengers (so every route counts equally)",
        "unit_of_comparison": unit,
        "tuning_fold": str(ORIGINS[0].date()),
        "folds_scored": [str(o.date()) for o in ORIGINS[1:]],
        "routes": ROUTES,
        "chronos_available": chronos is not None,
        "not_run": {"pickup": "monthly route totals have no booking curve"},
        "tuning": tuned,
        "overall": overall,
        "by_segment": {
            "horizon_months": by("horizon", "pinball_scaled"),
            "coverage_by_horizon": by("horizon", "covered"),
        },
        "seconds": seconds,
        "decision": pipeline.select(
            "demand_air",
            "dgca_domestic",
            scores,
            "pinball_scaled",
            unit,
            order,
            pipeline.fingerprint(series),
            False,
            "mean pinball loss over p10, p50, p90, scaled per route",
            coverage=bench.coverage(scores),
        ),
    }


LIMITS = [
    (
        "Route-month totals only: no seats, fares or bookings per flight. We found no public air "
        "dataset with both demand and seats beyond the Expedia fares (seats remaining only, "
        "capped at 10)."
    ),
    "Pickup is not a candidate: monthly route totals are not booking-curve data.",
    (
        "Domestic India only, route-month totals: not TBO bookings and not booking pace. The "
        "international DGCA file is quarterly and sets the synthetic world's growth rate only."
    ),
    (
        "US BTS T-100 was suggested as a source; its official page refused our automated "
        "request (docs/SOURCES.md D7), so it is not used."
    ),
    "The 2020-21 collapse is in the training history; scored origins start in late 2023.",
    (
        "Equal tuning effort: a 3-point grid each for LightGBM and CatBoost on the tuning fold; "
        "ETS selects its own form; seasonal naive and Chronos-2 (zero-shot) have nothing to "
        "tune."
    ),
]


def main() -> None:
    report = run()
    d, o = report["decision"], report["overall"]
    cover = {m: r["coverage_p10_p90"] for m, r in o.items()}
    best = o[d["best"]]["mean"]
    reason = (
        f"Lowest scaled pinball loss among models allowed to win: `{d['best']}`; chosen: "
        f"`{d['chosen']}`. Seasonal naive is {o['seasonal_naive']['mean'] / best - 1:+.1%} and "
        f"ETS {o['ets']['mean'] / best - 1:+.1%} against it. Coverage of p10-p90: "
        + ", ".join(f"{m} {c:.1%}" for m, c in cover.items())
        + f". Coverage guard: {d['coverage_guard']}."
    )
    text = bench.note(
        "demand_air",
        "How many passengers will fly each major Indian domestic route in each of the next six "
        "months, as a range? Air series and group blocks are sized on this.",
        "DGCA city-pair monthly passengers (REAL DATA, parsed by Vonter, ODbL), the 40 busiest "
        "directed routes, Apr 2015 to Oct 2026; quarterly origins Oct 2023 to Apr 2026 scored, "
        "Jul 2023 for tuning; 1-6 months ahead.",
        "Mean pinball loss over p10, p50, p90 scaled by each route's mean monthly passengers, per "
        "fold and route.",
        report,
        reason,
        LIMITS,
    )
    bench.write("demand_air", report, text.replace("demand_air.py", "air_demand.py"))
    print(json.dumps({"overall": o, "decision": {k: d[k] for k in ("best", "chosen")}}, indent=1))


if __name__ == "__main__":
    main()
