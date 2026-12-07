"""Demand forecast comparison: rooms (or seats) sold per night, 7-89 days ahead.

Run: uv run --group chronos python -m ml.tasks.demand [hotel|synthetic]
Without the `chronos` group, Chronos-2 is skipped and the report says so.

Rolling origins: first day of each month. The first origin tunes the gradient-boosting grids and
is not scored. At each origin, every model sees only what was known then:
  - finals (rooms sold) for nights before the origin,
  - rooms on the books for future nights, rebuilt as of the origin,
  - the calendar and holiday dates.
"""

import json
import sys

import numpy as np
import pandas as pd

from ml import bench, pipeline
from ml.data import external, hotel

H_MIN, H_MAX = 7, 90
ORDER = [
    "seasonal_naive",
    "pickup",
    "ets",
    "lightgbm",
    "lightgbm_cqr",
    "lightgbm_cqr_horizon",
    "catboost",
    "catboost_cqr",
    "chronos2",
]
CAL_DAYS = 90  # most recent finished nights held out to calibrate the ranges
MISS = 0.2  # target share outside p10-p90
FEATURES = [
    "series",
    "lead",
    "dow",
    "month",
    "doy",
    "holiday",
    "on_books",
    "ly_final",
    "recent_level",
    "on_books_vs_ly",
]
LGB_GRID = [
    {"num_leaves": 15, "learning_rate": 0.05, "n_estimators": 300},
    {"num_leaves": 31, "learning_rate": 0.05, "n_estimators": 500},
    {"num_leaves": 63, "learning_rate": 0.03, "n_estimators": 800},
]
CAT_GRID = [{"depth": 4}, {"depth": 6}, {"depth": 8}]


def hotel_inputs():
    nights = hotel.stay_nights(hotel.load()).rename(columns={"hotel": "series"})
    holidays = set(external.holiday_events("PT", range(2015, 2018))["starts_on"])
    span = (pd.Timestamp("2015-08-01"), pd.Timestamp("2017-08-31"))
    origins = pd.date_range("2016-08-01", "2017-06-01", freq="MS")
    return nights, holidays, span, origins, False


def synthetic_inputs(world=0):
    from ml import synth

    bookings = synth.load(world, "bookings")
    nights = pd.DataFrame(
        {
            "series": bookings["product_key"],
            "night": bookings["travel_date"],
            "booking_date": bookings["booked_at"].dt.tz_localize(None),
            "cancel_date": bookings["cancelled_at"].dt.tz_localize(None),
        }
    )
    events = synth.load(world, "events")
    holidays = set(events.loc[events["kind"] == "public_holiday", "starts_on"])
    span = (pd.Timestamp("2024-01-01"), pd.Timestamp("2026-12-31"))
    origins = pd.date_range("2025-08-01", "2026-09-01", freq="MS")
    return nights, holidays, span, origins, True


def finals(nights: pd.DataFrame, span) -> pd.DataFrame:
    live = nights[nights["cancel_date"].isna()]
    counts = live.groupby(["series", "night"]).size()
    full = pd.MultiIndex.from_product(
        [sorted(nights["series"].unique()), pd.date_range(*span, freq="D")],
        names=["series", "night"],
    )
    return counts.reindex(full, fill_value=0).rename("y").reset_index()


def on_books(
    nights: pd.DataFrame, origin: pd.Timestamp, h_min: int = H_MIN, h_max: int = H_MAX
) -> pd.DataFrame:
    window = nights[
        (nights["night"] >= origin + pd.Timedelta(days=h_min))
        & (nights["night"] < origin + pd.Timedelta(days=h_max))
    ]
    live = window[
        (window["booking_date"] < origin)
        & (window["cancel_date"].isna() | (window["cancel_date"] >= origin))
    ]
    return live.groupby(["series", "night"]).size().rename("on_books").reset_index()


def panel(nights, final, holidays, origins, h_min=H_MIN, h_max=H_MAX) -> pd.DataFrame:
    """One row per (origin, series, night) with features known at the origin and the final."""
    by_night = final.set_index(["series", "night"])["y"]
    series = final["series"].unique()
    rows = []
    for origin in origins:
        ahead = pd.date_range(
            origin + pd.Timedelta(days=h_min), origin + pd.Timedelta(days=h_max - 1), freq="D"
        )
        grid = pd.MultiIndex.from_product([series, ahead], names=["series", "night"])
        grid = grid.to_frame(index=False).merge(on_books(nights, origin, h_min, h_max), how="left")
        grid["on_books"] = grid["on_books"].fillna(0)
        grid["origin"] = origin
        recent = final[
            (final["night"] < origin) & (final["night"] >= origin - pd.Timedelta(days=28))
        ]
        level = recent.groupby("series")["y"].mean().rename("recent_level")
        rows.append(grid.merge(level, left_on="series", right_index=True, how="left"))
    out = pd.concat(rows, ignore_index=True)
    ly_key = pd.MultiIndex.from_arrays([out["series"], out["night"] - pd.Timedelta(days=364)])
    out["ly_final"] = by_night.reindex(ly_key).to_numpy()
    out["y"] = by_night.reindex(pd.MultiIndex.from_frame(out[["series", "night"]])).to_numpy()
    out["lead"] = (out["night"] - out["origin"]).dt.days
    out["dow"] = out["night"].dt.day_of_week
    out["month"] = out["night"].dt.month
    out["doy"] = out["night"].dt.day_of_year
    out["holiday"] = out["night"].isin(holidays).astype(int)
    out["on_books_vs_ly"] = out["on_books"] / out["ly_final"].replace(0, np.nan)
    out["series"] = out["series"].astype("category")
    return out


def _sorted(p10, p50, p90):
    stacked = np.sort(np.clip(np.vstack([p10, p50, p90]).astype(float), 0, None), axis=0)
    return stacked[0], stacked[1], stacked[2]


def seasonal_naive(train, test):
    """Same weekday 52 weeks earlier; interval from that rule's past errors per series."""
    hist = train.dropna(subset=["ly_final"])
    resid = (hist["y"] - hist["ly_final"]).groupby(hist["series"], observed=True)
    lo, hi = resid.quantile(0.1), resid.quantile(0.9)
    base = test["ly_final"].to_numpy()
    s = test["series"]
    low = base + s.map(lo).astype(float).to_numpy()
    high = base + s.map(hi).astype(float).to_numpy()
    return _sorted(low, base, high)


def pickup(train, test):
    """Additive pickup: on the books plus historical (final - on the books) at the same weekly
    lead bucket and weekday, per series, over the last 365 days of finished nights."""
    hist = train[train["night"] >= train["night"].max() - pd.Timedelta(days=365)].copy()
    test = test.copy()
    hist["pick"] = hist["y"] - hist["on_books"]
    for frame in (hist, test):
        frame["lead_bin"] = frame["lead"] // 7
    levels = [0.1, 0.5, 0.9]
    keys = ["series", "lead_bin", "dow"]
    fine = hist.groupby(keys, observed=True)["pick"].quantile(levels).unstack()
    coarse = hist.groupby(keys[:2], observed=True)["pick"].quantile(levels).unstack()
    fine.columns, coarse.columns = ["a", "b", "c"], ["d", "e", "f"]
    merged = test[keys].merge(fine, left_on=keys, right_index=True, how="left")
    merged = merged.merge(coarse, left_on=keys[:2], right_index=True, how="left")
    books = test["on_books"].to_numpy()
    out = [
        books + merged[x].fillna(merged[y]).fillna(0).to_numpy()
        for x, y in (("a", "d"), ("b", "e"), ("c", "f"))
    ]
    return _sorted(*out)


def _history(final, origin):
    hist = final[final["night"] < origin].rename(columns={"series": "unique_id", "night": "ds"})
    hist["unique_id"] = hist["unique_id"].astype(str)
    return hist


def _lookup(test, frame, cols):
    key = pd.MultiIndex.from_arrays([test["series"].astype(str), test["night"]])
    frame = frame.set_index(["unique_id", "ds"])
    return [frame[c].reindex(key).to_numpy() for c in cols]


def ets(final, origin, test):
    from statsforecast import StatsForecast
    from statsforecast.models import AutoETS

    model = StatsForecast(models=[AutoETS(season_length=7)], freq="D", n_jobs=1)
    fc = model.forecast(df=_history(final, origin), h=H_MAX, level=[80])
    fc = fc.reset_index() if "unique_id" not in fc.columns else fc
    return _sorted(*_lookup(test, fc, ["AutoETS-lo-80", "AutoETS", "AutoETS-hi-80"]))


def _chronos_forecasts(final, origins) -> dict:
    """Zero-shot Chronos-2 forecasts for every origin, plus seconds taken.

    Runs in a separate process (see `chronos_all`): PyTorch and LightGBM each bring an OpenMP
    runtime, and loading both in one process crashes on macOS.
    """
    import time

    from chronos import Chronos2Pipeline

    start = time.perf_counter()
    pipe = Chronos2Pipeline.from_pretrained("amazon/chronos-2", device_map="cpu")
    out = {}
    for origin in origins:
        hist = _history(final, origin).rename(columns={"y": "target"})
        out[origin] = pipe.predict_df(
            hist,
            prediction_length=H_MAX,
            quantile_levels=[0.1, 0.5, 0.9],
            id_column="unique_id",
            timestamp_column="ds",
            target="target",
        )
    return {"forecasts": out, "seconds": time.perf_counter() - start}


def chronos_all(final, origins) -> dict:
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=1, mp_context=context) as pool:
        return pool.submit(_chronos_forecasts, final, list(origins)).result()


def lightgbm(train, test, params):
    import lightgbm as lgb

    preds = []
    for q in bench.QUANTILES:
        model = lgb.LGBMRegressor(
            objective="quantile", alpha=q, random_state=0, verbose=-1, **params
        )
        model.fit(train[FEATURES], train["y"])
        preds.append(model.predict(test[FEATURES]))
    return _sorted(*preds)


def catboost(train, test, params):
    from catboost import CatBoostRegressor

    model = CatBoostRegressor(
        loss_function="MultiQuantile:alpha=0.1,0.5,0.9",
        iterations=500,
        learning_rate=0.05,
        random_seed=0,
        allow_writing_files=False,
        verbose=False,
        cat_features=["series"],
        **params,
    )

    def prepare(frame):
        return frame[FEATURES].assign(series=frame["series"].astype(str))

    model.fit(prepare(train), train["y"])
    pred = model.predict(prepare(test))
    return _sorted(pred[:, 0], pred[:, 1], pred[:, 2])


def _conformal_quantile(scores: np.ndarray) -> float:
    n = len(scores)
    if n == 0:
        return 0.0
    return float(np.quantile(scores, min(1.0, (1 - MISS) * (1 + 1 / n)), method="higher"))


def conformal(fn, params, train, test, p50, by_horizon=False):
    """Conformalised quantile regression (Romano, Patterson and Candes, 2019).

    The base model is refitted on training rows older than the last CAL_DAYS of finished nights;
    those recent nights are the calibration set. The p10/p90 bounds for the test rows are widened
    (or narrowed) by the conformal quantile of max(p10 - y, y - p90) on the calibration set, so
    about 80% of outcomes fall inside. With `by_horizon`, one adjustment per two-week lead band.
    The median `p50` comes from the model fitted on all training rows and is not changed.
    """
    cutoff = train["night"].max() - pd.Timedelta(days=CAL_DAYS)
    proper, cal = train[train["night"] <= cutoff], train[train["night"] > cutoff]
    lo_c, _, hi_c = fn(proper, cal, params)
    lo, _, hi = fn(proper, test, params)
    score = np.maximum(lo_c - cal["y"].to_numpy(), cal["y"].to_numpy() - hi_c)
    overall = _conformal_quantile(score)
    if by_horizon:
        bands = (
            pd.Series(score)
            .groupby((cal["lead"] // 14).to_numpy())
            .apply(lambda s: _conformal_quantile(s.to_numpy()))
        )
        adjust = (test["lead"] // 14).map(bands).fillna(overall).to_numpy()
    else:
        adjust = overall
    return _sorted(lo - adjust, p50, hi + adjust)


def _tune(fn, grid, train, test):
    losses = []
    for params in grid:
        p10, p50, p90 = fn(train, test, params)
        losses.append(float(bench.quantile_scores(test["y"], p10, p50, p90)["pinball"].mean()))
    return grid[int(np.argmin(losses))], losses


def has_chronos() -> bool:
    """Checks the package is installed without importing it (importing loads PyTorch)."""
    import importlib.util

    return importlib.util.find_spec("chronos") is not None


def run(
    kind: str = "hotel",
    inputs=None,
    train_series: set | None = None,
    test_series: set | None = None,
    dataset: str | None = None,
) -> dict:
    """Score every candidate on rolling origins. `inputs` replaces the built-in data (an upload
    or an unseen world). With `train_series`/`test_series` the trained models (LightGBM,
    CatBoost) learn only from `train_series` and every model is scored only on `test_series`;
    local methods (seasonal naive, pickup, ETS, Chronos-2) use the test series' own history,
    as they would in use."""
    if inputs is None:
        inputs = hotel_inputs() if kind == "hotel" else synthetic_inputs()
    nights, holidays, span, origins, synthetic = inputs
    dataset = dataset or kind
    final = finals(nights, span)
    train_origins = pd.date_range(span[0] + pd.Timedelta(days=35), origins[-1], freq="7D")
    full = panel(nights, final, holidays, sorted(set(train_origins) | set(origins)))
    chronos = chronos_all(final, origins[1:]) if has_chronos() else None

    tuned, seconds, scored = {}, {}, []
    for i, origin in enumerate(origins):
        train = full[full["origin"].isin(train_origins) & (full["night"] < origin)].copy()
        test = full[full["origin"] == origin].copy()
        if test_series is not None:
            test = test[test["series"].isin(test_series)].copy()
        learn = train if train_series is None else train[train["series"].isin(train_series)]
        if i == 0:
            tuned["lightgbm"], tuned["lightgbm_grid_losses"] = _tune(
                lightgbm, LGB_GRID, learn, test
            )
            tuned["catboost"], tuned["catboost_grid_losses"] = _tune(
                catboost, CAT_GRID, learn, test
            )
            continue
        preds = {}
        with bench.timer(seconds, "seasonal_naive"):
            preds["seasonal_naive"] = seasonal_naive(train, test)
        with bench.timer(seconds, "pickup"):
            preds["pickup"] = pickup(train, test)
        with bench.timer(seconds, "ets"):
            preds["ets"] = ets(final, origin, test)
        with bench.timer(seconds, "lightgbm"):
            preds["lightgbm"] = lightgbm(learn, test, tuned["lightgbm"])
        with bench.timer(seconds, "catboost"):
            preds["catboost"] = catboost(learn, test, tuned["catboost"])
        lgb_p50, cat_p50 = preds["lightgbm"][1], preds["catboost"][1]
        with bench.timer(seconds, "lightgbm_cqr"):
            preds["lightgbm_cqr"] = conformal(lightgbm, tuned["lightgbm"], learn, test, lgb_p50)
        with bench.timer(seconds, "lightgbm_cqr_horizon"):
            preds["lightgbm_cqr_horizon"] = conformal(
                lightgbm, tuned["lightgbm"], learn, test, lgb_p50, by_horizon=True
            )
        with bench.timer(seconds, "catboost_cqr"):
            preds["catboost_cqr"] = conformal(catboost, tuned["catboost"], learn, test, cat_p50)
        if chronos:
            fc = chronos["forecasts"][origin]
            preds["chronos2"] = _sorted(*_lookup(test, fc, ["0.1", "0.5", "0.9"]))
        for model, (p10, p50, p90) in preds.items():
            s = pd.DataFrame(bench.quantile_scores(test["y"], p10, p50, p90))
            s["model"], s["fold"] = model, str(origin.date())
            s["series"] = test["series"].astype(str).to_numpy()
            s["lead_bucket"] = pd.cut(test["lead"], [6, 14, 30, 60, 89]).astype(str).to_numpy()
            scored.append(s)
        print(f"{kind}: scored origin {origin.date()}", flush=True)

    if chronos:
        seconds["chronos2"] = chronos["seconds"]  # includes loading the model once
    scores = pd.concat(scored, ignore_index=True)
    unit = ["fold", "series"]
    order = [m for m in ORDER if m in set(scores["model"])]

    def by(segment, metric="pinball"):
        return {
            m: {
                str(k): float(v)
                for k, v in scores[scores["model"] == m].groupby(segment)[metric].mean().items()
            }
            for m in order
        }

    return {
        "task": f"demand_{dataset}",
        "synthetic": synthetic,
        "deciding_metric": "mean pinball loss over p10, p50, p90 (units per night)",
        "unit_of_comparison": unit,
        "tuning_fold": str(origins[0].date()),
        "folds_scored": [str(o.date()) for o in origins[1:]],
        "tuning": tuned,
        "chronos_available": chronos is not None,
        "overall": {
            m: bench.summarise(scores[scores["model"] == m], "pinball", unit) for m in order
        },
        "by_segment": {"series": by("series"), "lead_bucket": by("lead_bucket")},
        "coverage_p10_p90_by_segment": {
            "series": by("series", "covered"),
            "lead_bucket": by("lead_bucket", "covered"),
        },
        "seconds": seconds,
        "decision": pipeline.select(
            "demand",
            dataset,
            scores,
            "pinball",
            unit,
            order,
            pipeline.fingerprint(nights),
            synthetic,
            "mean pinball loss over p10, p50, p90 (units per night)",
            coverage=bench.coverage(scores),
        ),
    }


QUESTION = (
    "How many rooms (or seats) will be sold for each night 7-89 days ahead, as a range "
    "(p10, p50, p90), so a buyer can size a commitment?"
)
DATA = {
    "hotel": "Portugal hotel bookings (Antonio et al.), two hotels. Finals per night rebuilt from "
    "bookings net of cancellations; rooms on the books rebuilt as of each origin. Ten monthly "
    "origins Sep 2016 to Jun 2017 scored; Aug 2016 used for tuning only.",
    "synthetic": "SYNTHETIC world seed 0 (`ml/synth.py`), 17 products. Target is observed sales, "
    "which sold-outs cap. Thirteen monthly origins Sep 2025 to Sep 2026 scored; Aug 2025 used "
    "for tuning only.",
}
LIMITS = [
    "Targets are sales, which sold-out nights cap; sold-out correction is a separate task.",
    (
        "Equal tuning effort: a 3-point grid for each boosting model on the tuning fold; ETS selects "
        "its own form; seasonal naive, pickup and Chronos-2 (zero-shot) have nothing to tune."
    ),
    (
        "ETS and Chronos-2 see only past finals, not rooms on the books, which pickup and the "
        "boosting models use. This is each method's standard input, not an equal information set."
    ),
    "Real-data results cover two hotels; they may not transfer to other properties or to air.",
    (
        "Conformal calibration assumes the last 90 days of finished nights behave like the "
        "coming ones; a sudden shift (new season, disruption) breaks that, and coverage by "
        "horizon is reported so the gap is visible."
    ),
    (
        "Coverage guard: a range forecast whose p10-p90 coverage is outside 75-85% cannot be "
        "chosen unless every candidate fails (ml/bench.py)."
    ),
]


def reason(report: dict) -> str:
    d = report["decision"]
    best, chosen = d["best"], d["chosen"]
    order = list(report["overall"])
    cover = {m: r["coverage_p10_p90"] for m, r in report["overall"].items()}
    guard = d.get("coverage_guard", "not applied")
    lines = []
    if d.get("best_ignoring_guard") and d["best_ignoring_guard"] != best:
        lowest = d["best_ignoring_guard"]
        lines.append(
            f"`{lowest}` had the lowest pinball loss overall, but its p10-p90 range held "
            f"{cover[lowest]:.1%} of outcomes, outside the 75-85% target, so it could not win."
        )
    if chosen != best:
        gap = d["vs_best"][chosen]["gap_vs_best_pct"] * 100
        lines.append(
            f"Among eligible models `{best}` was lowest; `{chosen}` is simpler, within "
            f"{gap:.1f}% and not significantly worse, so it is preferred."
        )
    else:
        simpler = [m for m in order[: order.index(best)] if d["vs_best"][m].get("eligible", True)]
        detail = ", ".join(
            f"`{m}` {d['vs_best'][m]['gap_vs_best_pct'] * 100:+.1f}%"
            + (" (significant)" if d["vs_best"][m]["significantly_worse"] else "")
            for m in simpler
        )
        lines.append(
            f"`{best}` had the lowest pinball loss among eligible models and no simpler eligible "
            f"model came within the rule: {detail or 'it is the simplest eligible candidate'}."
        )
    lines.append(f"Chosen model coverage: {cover[chosen]:.1%}. Coverage guard: {guard}.")
    return " ".join(lines)


def write_note(kind: str, report: dict) -> None:
    metric = "Mean pinball loss over p10, p50 and p90, averaged per fold and series."
    text = bench.note(
        f"demand_{kind}", QUESTION, DATA[kind], metric, report, reason(report), LIMITS
    )
    bench.write(
        f"demand_{kind}", report, text.replace(f"ml/tasks/demand_{kind}.py", "ml/tasks/demand.py")
    )


def main(kind: str = "hotel") -> None:
    report = run(kind)
    write_note(kind, report)
    print(json.dumps(report["decision"], indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "hotel")
