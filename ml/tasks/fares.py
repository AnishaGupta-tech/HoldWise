"""Fare movement comparison: what will this flight's fare be 7 search days from now?

Run: uv run python -m ml.tasks.fares [us|expedia]

Each row is one flight (US: route and departure date, cheapest fare; Expedia: one non-stop
itinerary, `legId`) on one search date. Target: the same flight's fare on the search date 7 days
later. A row enters training only once that later fare has been observed (target known before
the origin). Monthly origins by search date; the first tunes LightGBM and is not scored.
"""

import json
import sys
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from ml import bench, pipeline
from ml.data import aviation

ORDER = ["last_price", "lightgbm", "lightgbm_cqr"]
CAL_DAYS = 14  # most recent search days with a known target, held out to calibrate ranges
STEP = 7
GRID = [
    {"num_leaves": 31, "learning_rate": 0.05, "n_estimators": 300},
    {"num_leaves": 63, "learning_rate": 0.05, "n_estimators": 500},
    {"num_leaves": 127, "learning_rate": 0.03, "n_estimators": 800},
]


def rows(kind: str, labelled_only: bool = True) -> tuple[pd.DataFrame, list[str], pd.DatetimeIndex]:
    """Rows with features; `labelled_only=False` also keeps the latest search days, whose fare
    7 days later is not known yet (for the outlook)."""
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
    if labelled_only:
        frame = frame.dropna(subset=["y"])
    frame = frame.reset_index(drop=True)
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


def lightgbm_cqr(train, test, features, params, p50):
    """Conformalised quantile regression: refit on rows older than the last CAL_DAYS of known
    targets, widen p10/p90 by the conformal quantile of misses on those recent rows."""
    from ml.tasks import demand

    cutoff = train["search_date"].max() - pd.Timedelta(days=CAL_DAYS)
    proper, cal = train[train["search_date"] <= cutoff], train[train["search_date"] > cutoff]
    lo_c, _, hi_c = lightgbm(proper, cal, features, params)
    lo, _, hi = lightgbm(proper, test, features, params)
    y = cal["y"].to_numpy()
    adjust = demand._conformal_quantile(np.maximum(lo_c - y, y - hi_c))
    stacked = np.sort(np.clip(np.vstack([lo - adjust, p50, hi + adjust]), 0, None), axis=0)
    return stacked


@cache
def outlook_model(kind: str = "us") -> dict:
    """The chosen fares model (lightgbm_cqr, tuned settings from the task report) fitted on every
    row whose fare 7 days later is known at the latest search date, for `outlook`."""
    import lightgbm as lgb

    from ml.tasks import demand

    frame, features, _ = rows(kind, labelled_only=False)
    as_of = frame["search_date"].max()
    train = frame[frame["y"].notna()].copy()
    latest = frame[frame["search_date"] == as_of].copy()
    add_route_level(train, latest)
    report = bench.REPORTS / f"fares_{kind}.json"
    params = json.loads(report.read_text())["tuning"]["chosen"] if report.exists() else GRID[0]
    cutoff = train["search_date"].max() - pd.Timedelta(days=CAL_DAYS)
    proper, cal = train[train["search_date"] <= cutoff], train[train["search_date"] > cutoff]

    def fit(frame, q):
        model = lgb.LGBMRegressor(
            objective="quantile", alpha=q, random_state=0, verbose=-1, **params
        )
        return model.fit(frame[features], np.log(frame["y"] / frame["fare"]))

    lo, hi = fit(proper, 0.1), fit(proper, 0.9)
    y = cal["y"].to_numpy()
    fare = cal["fare"].to_numpy()
    misses = np.maximum(
        fare * np.exp(lo.predict(cal[features])) - y, y - fare * np.exp(hi.predict(cal[features]))
    )
    return {
        "kind": kind,
        "as_of": as_of,
        "latest": latest,
        "features": features,
        "models": (lo, fit(train, 0.5), hi),
        "adjust": float(demand._conformal_quantile(misses)),
        "params": params,
        "train_rows": len(train),
    }


def outlook(route: str, kind: str = "us") -> pd.DataFrame:
    """Fare 7 search days ahead (p10, p50, p90) for every flight on `route` searchable on the
    latest search date, from `outlook_model`: one row per departure date."""
    m = outlook_model(kind)
    part = m["latest"][m["latest"]["route"].astype(str) == route]
    fare = part["fare"].to_numpy()
    lo, mid, hi = (fare * np.exp(model.predict(part[m["features"]])) for model in m["models"])
    band = np.sort(np.clip(np.vstack([lo - m["adjust"], mid, hi + m["adjust"]]), 0, None), axis=0)
    return pd.DataFrame(
        {
            "departure_date": part["departure_date"].to_numpy(),
            "days_before": part["days_before"].to_numpy(),
            "fare": fare,
            "p10": band[0],
            "p50": band[1],
            "p90": band[2],
        }
    ).sort_values("departure_date", ignore_index=True)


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
        with bench.timer(seconds, "lightgbm_cqr"):
            preds["lightgbm_cqr"] = lightgbm_cqr(
                train, test, features, tuned["chosen"], preds["lightgbm"][1]
            )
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
        "decision": pipeline.select(
            "fares",
            kind,
            scores,
            "pinball",
            unit,
            ORDER,
            pipeline.fingerprint(frame[["route", "departure_date", "search_date", "fare", "y"]]),
            False,
            "mean pinball loss over p10, p50, p90 of the fare 7 days later (USD)",
            coverage=bench.coverage(scores),
        ),
    }


LEGS = Path(__file__).resolve().parents[2] / "data" / "processed" / "expedia" / "legs.parquet"
TRAIN_ROWS = 2_000_000  # training sample per fold (deterministic hash sample)
BATCH = 1_000_000
FULL_FEATURES = [
    "route",
    "days_before",
    "dow_departure",
    "dow_search",
    "fare",
    "change_7d",
    "fare_vs_route",
    "offers",
    "seats_remaining",
    "basic_economy",
    "non_stop",
]


def _prepare(frame: pd.DataFrame, routes: pd.Index, level: pd.Series) -> pd.DataFrame:
    frame = frame.copy()
    for column in ("departure_date", "search_date"):
        frame[column] = pd.to_datetime(frame[column])
    frame["change_7d"] = np.log(frame["fare"] / frame["fare_prev"])
    frame["dow_departure"] = frame["departure_date"].dt.day_of_week
    frame["dow_search"] = frame["search_date"].dt.day_of_week
    frame["fare_vs_route"] = np.log(frame["fare"] / frame["route"].map(level).astype(float))
    frame["route"] = pd.Categorical(frame["route"], categories=routes)
    for column in ("offers", "seats_remaining", "basic_economy", "non_stop"):
        frame[column] = frame[column].astype(float)
    return frame


def _fit_quantiles(train, params):
    import lightgbm as lgb

    target = np.log(train["y"] / train["fare"])
    models = []
    for q in bench.QUANTILES:
        model = lgb.LGBMRegressor(
            objective="quantile", alpha=q, random_state=0, verbose=-1, **params
        )
        models.append(model.fit(train[FULL_FEATURES], target))
    return models


def _predict(models, frame):
    out = [frame["fare"].to_numpy() * np.exp(m.predict(frame[FULL_FEATURES])) for m in models]
    return np.sort(np.vstack(out), axis=0)


def run_full(path: Path = LEGS) -> dict:
    """Expedia, every route: train on a hash sample of known rows, score every test row in
    batches streamed from Parquet (never the whole table in pandas)."""
    import duckdb

    from ml.tasks import demand

    con = duckdb.connect()
    con.execute("set threads = 4")
    src = f"read_parquet('{path}')"
    total_rows = con.execute(f"select count(*) from {src}").fetchone()[0]
    routes = pd.Index(
        sorted(r for (r,) in con.execute(f"select distinct route from {src}").fetchall())
    )
    origins = pd.date_range("2022-06-01", "2022-09-01", freq="MS")
    end = pd.Timestamp(con.execute(f"select max(search_date) from {src}").fetchone()[0])
    tuned, seconds, unit_rows, sums, rows_scored, train_sizes = {}, {}, [], {}, 0, {}
    for i, origin in enumerate(origins):
        known = f"search_date + interval {STEP} day < date '{origin.date()}'"
        n_known = con.execute(f"select count(*) from {src} where {known}").fetchone()[0]
        keep = max(1, int(np.ceil(1000 * TRAIN_ROWS / max(n_known, 1))))
        train = con.execute(
            f"select * from {src} where {known} "
            f"and hash(leg_id || cast(search_date as varchar)) % 1000 < {keep} "
            "order by search_date, route, leg_id"
        ).df()
        level = train.groupby("route")["fare"].median()
        train = _prepare(train, routes, level)
        train_sizes[str(origin.date())] = len(train)
        cutoff = train["search_date"].max() - pd.Timedelta(days=CAL_DAYS)
        proper, cal = train[train["search_date"] <= cutoff], train[train["search_date"] > cutoff]
        if i == 0:
            window = (
                f"search_date >= date '{origin.date()}' and search_date < date "
                f"'{(origin + pd.DateOffset(months=1)).date()}'"
            )
            sample = _prepare(
                con.execute(
                    f"select * from {src} where {window} "
                    "and hash(leg_id || cast(search_date as varchar)) % 1000 < 20"
                ).df(),
                routes,
                level,
            )
            losses = []
            for params in GRID:
                p10, p50, p90 = _predict(_fit_quantiles(train, params), sample)
                losses.append(
                    float(bench.quantile_scores(sample["y"], p10, p50, p90)["pinball"].mean())
                )
            tuned = {
                "chosen": GRID[int(np.argmin(losses))],
                "grid_pinball": losses,
                "tuning_rows": len(sample),
            }
            continue
        with bench.timer(seconds, "lightgbm"):
            full_models = _fit_quantiles(train, tuned["chosen"])
        with bench.timer(seconds, "lightgbm_cqr"):
            proper_models = _fit_quantiles(proper, tuned["chosen"])
            lo_c, _, hi_c = _predict(proper_models, cal)
            y_c = cal["y"].to_numpy()
            adjust = demand._conformal_quantile(np.maximum(lo_c - y_c, y_c - hi_c))
        ratio = np.log(train["y"] / train["fare"])
        bucket = train["days_before"] // 7
        lo_r, hi_r = ratio.groupby(bucket).quantile(0.1), ratio.groupby(bucket).quantile(0.9)
        stop = min(origin + pd.DateOffset(months=1), end + pd.Timedelta(days=1))
        reader = con.sql(
            f"select * from {src} where search_date >= date '{origin.date()}' "
            f"and search_date < date '{stop.date()}'"
        ).fetch_arrow_reader(BATCH)
        for batch in reader:
            test = _prepare(batch.to_pandas(), routes, level)
            fare = test["fare"].to_numpy()
            tb = test["days_before"] // 7
            preds = {
                "last_price": (
                    fare * np.exp(tb.map(lo_r).fillna(ratio.quantile(0.1)).to_numpy()),
                    fare,
                    fare * np.exp(tb.map(hi_r).fillna(ratio.quantile(0.9)).to_numpy()),
                )
            }
            with bench.timer(seconds, "lightgbm"):
                preds["lightgbm"] = _predict(full_models, test)
            with bench.timer(seconds, "lightgbm_cqr"):
                lo, _, hi = _predict(proper_models, test)
                preds["lightgbm_cqr"] = np.sort(
                    np.clip(np.vstack([lo - adjust, preds["lightgbm"][1], hi + adjust]), 0, None),
                    axis=0,
                )
            keys = pd.DataFrame(
                {
                    "route": test["route"].astype(str).to_numpy(),
                    "days_bucket": pd.cut(test["days_before"], [0, 14, 30, 60])
                    .astype(str)
                    .to_numpy(),
                    "seats": pd.cut(test["seats_remaining"], [-1, 0, 3, 6, 10])
                    .astype(str)
                    .to_numpy(),
                    "non_stop": test["non_stop"]
                    .map({1.0: "non_stop", 0.0: "with_stops"})
                    .to_numpy(),
                }
            )
            for model, (p10, p50, p90) in preds.items():
                s = pd.DataFrame(bench.quantile_scores(test["y"], p10, p50, p90))
                s = pd.concat([s, keys], axis=1)
                for segment in ("route", "days_bucket", "seats", "non_stop"):
                    agg = s.groupby(segment)[
                        ["pinball", "abs_error", "error", "covered", "actual"]
                    ].sum()
                    agg["n"] = s.groupby(segment).size()
                    key = (model, str(origin.date()), segment)
                    sums[key] = agg if key not in sums else sums[key].add(agg, fill_value=0)
            rows_scored += len(test)
        print(f"fares expedia full: scored origin {origin.date()}", flush=True)
    # Per-unit (fold, route) means for the choice rule; pooled sums for the rest.
    for (model, fold, segment), agg in sums.items():
        if segment != "route":
            continue
        for route, r in agg.iterrows():
            unit_rows.append(
                {
                    "model": model,
                    "fold": fold,
                    "route": route,
                    "pinball": r["pinball"] / r["n"],
                    "covered": r["covered"] / r["n"],
                }
            )
    units = pd.DataFrame(unit_rows)
    overall, by_segment = {}, {}
    for model in ORDER:
        route_aggs = [a for (m, _, seg), a in sums.items() if m == model and seg == "route"]
        pooled = sum(a.sum() for a in route_aggs)
        part = units[units["model"] == model]
        per_unit = part["pinball"]
        overall[model] = {
            "mean": float(per_unit.mean()),
            "sd_across_units": float(per_unit.std(ddof=1)),
            "wape": float(pooled["abs_error"] / pooled["actual"]),
            "bias_pct": float(pooled["error"] / pooled["actual"]),
            "coverage_p10_p90": float(pooled["covered"] / pooled["n"]),
            "pooled_pinball": float(pooled["pinball"] / pooled["n"]),
        }
        for segment in ("days_bucket", "seats", "non_stop", "route"):
            aggs = [a for (m, _, seg), a in sums.items() if m == model and seg == segment]
            total = aggs[0]
            for a in aggs[1:]:
                total = total.add(a, fill_value=0)
            by_segment.setdefault(segment, {})[model] = {
                str(k): {
                    "pinball": float(r["pinball"] / r["n"]),
                    "coverage_p10_p90": float(r["covered"] / r["n"]),
                    "rows": int(r["n"]),
                }
                for k, r in total.iterrows()
            }
    coverage = {m: overall[m]["coverage_p10_p90"] for m in ORDER}
    return {
        "task": "fares_expedia",
        "synthetic": False,
        "licence_note": "Declared CC BY 4.0; collected from Expedia by the uploader.",
        "deciding_metric": "mean pinball loss over p10, p50, p90 of the fare 7 days later (USD)",
        "unit_of_comparison": ["fold", "route"],
        "tuning_fold": str(origins[0].date()),
        "folds_scored": [str(o.date()) for o in origins[1:]],
        "rows_available_with_target": int(total_rows),
        "rows_scored": int(rows_scored),
        "training_rows_per_fold": train_sizes,
        "routes": len(routes),
        "tuning": tuned,
        "features": FULL_FEATURES,
        "overall": overall,
        "by_segment": by_segment,
        "seconds": seconds,
        "decision": pipeline.select(
            "fares",
            "expedia",
            units,
            "pinball",
            ["fold", "route"],
            ORDER,
            format(
                con.execute(
                    f"select bit_xor(hash(leg_id, search_date, fare, y)) from {src}"
                ).fetchone()[0],
                "016x",
            )[:16],
            False,
            "mean pinball loss over p10, p50, p90 of the fare 7 days later (USD)",
            coverage=coverage,
        ),
    }


DATA = {
    "us": "Airfare time machine, US, 50 routes; cheapest fare per route, departure and search "
    "date; searches Mar-Sep 2026 (research and education use only). Origins Jun-Sep 2026 "
    "scored; May 2026 used for tuning only.",
    "expedia": "Expedia flight prices, searches Apr-Oct 2022, ALL itineraries on all routes "
    "(built out of core by scripts/build_expedia_legs.py): one row per itinerary (`legId`) and "
    "search day with seats remaining as displayed (0-10). Training per fold: a deterministic "
    "hash sample of up to 2 million rows known before the origin; scoring: every row in the "
    "test month. Origins Jul-Sep 2022 scored; Jun 2022 used for tuning only.",
    "expedia_sample": "Expedia flight prices, searches Apr-Oct 2022: a fixed 10% hash sample of "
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
    report = run_full() if kind == "expedia" else run(kind)
    d, o = report["decision"], report["overall"]
    cover = {m: r["coverage_p10_p90"] for m, r in o.items()}
    reason = (
        f"Lowest pinball loss among models allowed to win: `{d['best']}`; chosen: "
        f"`{d['chosen']}` (coverage {cover[d['chosen']]:.1%}). Last price is "
        f"{o['last_price']['mean'] / o[d['best']]['mean'] - 1:+.1%} against it. Coverage of "
        "p10-p90: "
        + ", ".join(f"{m} {c:.1%}" for m, c in cover.items())
        + f". Coverage guard: {d['coverage_guard']}."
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
