"""Sold-out correction comparison: recover true demand from sales capped by sold-outs.

Run: uv run python -m ml.tasks.unconstrain

Three settings, all with known true demand:
  synthetic  SYNTHETIC world seed 0: sales = min(demand, capacity), sold-out flag known.
  hotel      Portugal hotels: real nightly rooms sold, capped artificially at each hotel's 85th
             percentile; the uncapped value is the truth.
  retail     FreshRetailNet: real daily sales on days with no stock-out hour (fully observed),
             capped artificially at each series' 75th percentile.
Each method fits demand = f(features) on censored training data; the score is the error against
true demand on later, held-out dates. There is nothing to tune, so every fold is scored.
"""

import itertools
import json

import numpy as np
import pandas as pd
from scipy import optimize, stats

from ml import bench, pipeline

ORDER = ["sales_as_demand", "drop_soldout", "em", "tobit", "censored_quantile"]


def ols(x, y):
    return np.linalg.lstsq(x, y, rcond=None)[0]


def _mills(z):
    """phi(z) / (1 - Phi(z)), computed in logs for stability."""
    return np.exp(stats.norm.logpdf(z) - stats.norm.logsf(z))


def tobit(x, y, cap, censored):
    """Right-censored normal regression by maximum likelihood (analytic gradient)."""
    beta0 = ols(x, y)
    theta0 = np.concatenate([beta0, [np.log(np.std(y - x @ beta0) + 1e-3)]])

    def nll(theta):
        beta, log_sigma = theta[:-1], theta[-1]
        sigma = np.exp(log_sigma)
        mu = x @ beta
        z_u = (y - mu) / sigma
        z_c = (cap - mu) / sigma
        ll = np.where(censored, stats.norm.logsf(z_c), stats.norm.logpdf(z_u) - log_sigma)
        lam = _mills(z_c)
        d_mu = np.where(censored, lam / sigma, z_u / sigma)
        d_log_sigma = np.where(censored, lam * z_c, z_u**2 - 1)
        return -ll.sum(), -np.concatenate([x.T @ d_mu, [d_log_sigma.sum()]])

    result = optimize.minimize(nll, theta0, jac=True, method="L-BFGS-B")
    return result.x[:-1]


def em(x, y, cap, censored, iterations=200):
    """EM for a right-censored normal model: replace censored values by their expected value
    given demand >= cap, refit, repeat until the coefficients stop moving."""
    beta = ols(x, y)
    sigma = np.std(y - x @ beta) + 1e-3
    for _ in range(iterations):
        mu = x @ beta
        z = (cap - mu) / sigma
        lam = _mills(z)
        filled = np.where(censored, mu + sigma * lam, y)
        variance = np.where(censored, sigma**2 * (1 + z * lam - lam**2), 0.0)
        new_beta = ols(x, filled)
        sigma = float(np.sqrt(((filled - x @ new_beta) ** 2 + variance).mean())) + 1e-6
        done = np.max(np.abs(new_beta - beta)) < 1e-6
        beta = new_beta
        if done:
            break
    return beta


def censored_quantile(x, y, cap, iterations=10):
    """Powell's censored median regression by iterated linear programming (Buchinsky): fit a
    median regression on rows whose current prediction is below the cap, until stable."""
    from sklearn.linear_model import QuantileRegressor

    keep = np.ones(len(y), bool)
    beta = None
    for _ in range(iterations):
        model = QuantileRegressor(quantile=0.5, alpha=0.0, fit_intercept=False, solver="highs")
        beta = model.fit(x[keep], y[keep]).coef_
        new_keep = x @ beta < cap
        if (new_keep == keep).all():
            break
        keep = new_keep
    return beta


def predict_all(x_train, y, cap, censored, x_test, seconds) -> dict:
    fits = {
        "sales_as_demand": lambda: ols(x_train, y),
        "drop_soldout": lambda: ols(x_train[~censored], y[~censored]),
        "em": lambda: em(x_train, y, cap, censored),
        "tobit": lambda: tobit(x_train, y, cap, censored),
        "censored_quantile": lambda: censored_quantile(x_train, y, cap),
    }
    preds = {}
    for name, fit in fits.items():
        with bench.timer(seconds, name):
            preds[name] = np.clip(x_test @ fit(), 0, None)
    return preds


def synthetic_setting():
    from ml import synth

    t = synth.load(0, "truth")
    frame = pd.DataFrame(
        {
            "series": t["product_key"],
            "date": t["travel_date"],
            "truth": t["true_demand"].astype(float),
            "sales": t["sold"].astype(float),
            "cap": t["capacity"].astype(float),
            "censored": t["sold_out"].to_numpy(),
        }
    )
    frame["dow"] = frame["date"].dt.day_of_week
    frame["month"] = frame["date"].dt.month
    origins = pd.date_range("2025-05-01", "2026-09-01", freq="4MS")
    return frame, ["series", "dow", "month"], origins, True


def hotel_setting():
    from ml.data import hotel

    sold = hotel.rooms_sold(hotel.stay_nights(hotel.load()))
    sold = sold[sold["night"].between("2015-08-01", "2017-08-31")]
    frame = pd.DataFrame(
        {"series": sold["hotel"], "date": sold["night"], "truth": sold["rooms"].astype(float)}
    )
    frame["cap"] = frame.groupby("series")["truth"].transform(lambda s: s.quantile(0.85))
    frame["sales"] = np.minimum(frame["truth"], frame["cap"])
    frame["censored"] = (frame["truth"] >= frame["cap"]).to_numpy()
    frame["dow"] = frame["date"].dt.day_of_week
    frame["month"] = frame["date"].dt.month
    origins = pd.date_range("2016-09-01", "2017-05-01", freq="4MS")
    return frame, ["series", "dow", "month"], origins, False


def retail_setting(series: int = 300):
    from ml.data import retail

    daily = retail.load_daily("train", series=series)
    daily = daily[daily["stockout_hours"] == 0]  # fully observed days only
    frame = pd.DataFrame(
        {
            "series": daily["store_id"].astype(str) + "-" + daily["product_id"].astype(str),
            "date": daily["date"],
            "truth": daily["sale_amount"].astype(float),
            "dow": daily["date"].dt.day_of_week,
            "discount": (daily["discount"] * 10).round().astype(int),
            "holiday": daily["holiday_flag"],
            "activity": daily["activity_flag"],
        }
    )
    frame["cap"] = frame.groupby("series")["truth"].transform(lambda s: s.quantile(0.75))
    frame["sales"] = np.minimum(frame["truth"], frame["cap"])
    frame["censored"] = (frame["truth"] >= frame["cap"]).to_numpy()
    origins = pd.to_datetime(["2024-05-28", "2024-06-11"])
    return frame, ["series", "dow", "discount", "holiday", "activity"], origins, False


def retail_real_setting(series: int = 300):
    """FreshRetailNet with its REAL stock-outs: a day with any stock-out hour (6:00-22:00) is
    censored at its observed sales (true demand was at least that). Scored only on later days
    with no stock-out hour, where sales are the true demand."""
    from ml.data import retail

    daily = retail.load_daily("train", series=series)
    censored = (daily["stockout_hours"] > 0).to_numpy()
    sales = daily["sale_amount"].astype(float).to_numpy()
    frame = pd.DataFrame(
        {
            "series": daily["store_id"].astype(str) + "-" + daily["product_id"].astype(str),
            "date": daily["date"],
            "truth": np.where(censored, np.nan, sales),
            "sales": sales,
            "cap": np.where(censored, sales, np.inf),
            "censored": censored,
            "dow": daily["date"].dt.day_of_week,
            "discount": (daily["discount"] * 10).round().astype(int),
            "holiday": daily["holiday_flag"],
            "activity": daily["activity_flag"],
        }
    )
    origins = pd.to_datetime(["2024-05-28", "2024-06-11"])
    return frame, ["series", "dow", "discount", "holiday", "activity"], origins, False


def run_setting(name, frame, columns, origins) -> tuple[pd.DataFrame, dict]:
    x_all = pd.get_dummies(frame[columns].astype(str), drop_first=True, dtype=float)
    x_all.insert(0, "const", 1.0)
    x_all = x_all.to_numpy()
    rows, seconds = [], {}
    bounds = [*origins, frame["date"].max() + pd.Timedelta(days=1)]
    for origin, end in itertools.pairwise(bounds):
        train = (frame["date"] < origin).to_numpy()
        # Score only rows whose true demand is known (real stock-out days are not).
        test = (
            (frame["date"] >= origin) & (frame["date"] < end) & frame["truth"].notna()
        ).to_numpy()
        preds = predict_all(
            x_all[train],
            frame["sales"].to_numpy()[train],
            frame["cap"].to_numpy()[train],
            frame["censored"].to_numpy()[train],
            x_all[test],
            seconds,
        )
        truth = frame["truth"].to_numpy()[test]
        part = frame[test]
        for model, p in preds.items():
            rows.append(
                pd.DataFrame(
                    {
                        "model": model,
                        "fold": str(origin.date()),
                        "series": part["series"].to_numpy(),
                        "abs_error": np.abs(p - truth),
                        "error": p - truth,
                        "actual": truth,
                        "censoring": np.where(part["censored"], "would_sell_out", "below_cap"),
                    }
                )
            )
        print(f"unconstrain {name}: scored origin {origin.date()}", flush=True)
    return pd.concat(rows, ignore_index=True), seconds


def report_for(name, scores, seconds, synthetic, share_censored, data_fingerprint) -> dict:
    unit = ["fold", "series"]
    per_unit = scores.groupby(["model", *unit])[["abs_error", "actual"]].sum().reset_index()
    per_unit = per_unit[per_unit["actual"] > 0]
    per_unit["wape"] = per_unit["abs_error"] / per_unit["actual"]
    overall, by_censoring = {}, {}
    for model in ORDER:
        part = scores[scores["model"] == model]
        units = per_unit[per_unit["model"] == model]
        overall[model] = {
            "mean": float(units["wape"].mean()),
            "sd_across_units": float(units["wape"].std(ddof=1)),
            "wape_pooled": float(part["abs_error"].sum() / part["actual"].sum()),
            "bias_pct": float(part["error"].sum() / part["actual"].sum()),
        }
        by_censoring[model] = {
            str(k): float(g["abs_error"].sum() / g["actual"].sum())
            for k, g in part.groupby("censoring")
        }
    return {
        "task": f"unconstrain_{name}",
        "synthetic": synthetic,
        "deciding_metric": "WAPE of predicted demand against true demand, per fold and series",
        "unit_of_comparison": unit,
        "folds_scored": sorted(scores["fold"].unique()),
        "share_rows_censored": share_censored,
        "overall": overall,
        "by_segment": {"censoring": by_censoring},
        "seconds": seconds,
        "decision": pipeline.select(
            "unconstrain",
            name,
            per_unit,
            "wape",
            unit,
            ORDER,
            data_fingerprint,
            synthetic,
            "WAPE of predicted demand against true demand, per fold and series",
        ),
    }


DATA = {
    "synthetic": "SYNTHETIC world seed 0: daily sales per product capped at capacity; true "
    "demand known. Features: product, weekday, month. Folds every 4 months from May 2025.",
    "hotel": "Portugal hotels: real rooms sold per night, capped artificially at each hotel's "
    "85th percentile; the uncapped count is the truth. Features: hotel, weekday, month.",
    "retail": "FreshRetailNet-50K, 300 store-product series, fully observed days only (no "
    "stock-out hour), capped artificially at each series' 75th percentile. Features: series, "
    "weekday, discount, holiday, promotion. Two 2-week test windows.",
    "retail_real_stockouts": "FreshRetailNet-50K, 300 store-product series, REAL stock-outs: "
    "days with any stock-out hour are treated as censored at their observed sales (demand was "
    "at least that); scored only on later days with no stock-out hour, where sales equal "
    "demand. Same features and test windows as the capped setting.",
}
LIMITS = [
    (
        "Artificial caps on real data test the statistics of censoring, not why real sell-outs "
        "happen. Real stock-out days in FreshRetailNet are excluded: their true demand is unknown."
    ),
    (
        "All methods share one linear demand specification and the same features, so the "
        "comparison isolates the treatment of censoring, not the demand model."
    ),
    "EM and Tobit assume normal errors; censored quantile regression does not. Nothing is tuned.",
]


def main() -> None:
    settings = {
        "synthetic": synthetic_setting,
        "hotel": hotel_setting,
        "retail": retail_setting,
        "retail_real_stockouts": retail_real_setting,
    }
    summary = {}
    for name, build in settings.items():
        frame, columns, origins, synthetic = build()
        scores, seconds = run_setting(name, frame, columns, origins)
        report = report_for(
            name,
            scores,
            seconds,
            synthetic,
            float(frame["censored"].mean()),
            pipeline.fingerprint(frame[["series", "date", "truth", "sales", "cap"]]),
        )
        d, o = report["decision"], report["overall"]
        reason = (
            f"`{d['best']}` had the lowest WAPE against true demand. Treating sales as demand "
            f"has bias {o['sales_as_demand']['bias_pct']:+.1%}; the chosen method, "
            f"`{d['chosen']}`, has bias {o[d['chosen']]['bias_pct']:+.1%}."
        )
        text = bench.note(
            f"unconstrain_{name}",
            "On sold-out days sales understate demand. Which correction recovers true demand "
            "best, so buyers do not under-buy where demand was hidden?",
            DATA[name],
            "WAPE (sum of absolute errors / sum of true demand) against true demand on "
            "held-out dates, per fold and series.",
            report,
            reason,
            LIMITS,
        )
        task = f"unconstrain_{name}"
        bench.write(task, report, text.replace(f"{task}.py", "unconstrain.py"))
        summary[name] = {"chosen": d["chosen"], "best": d["best"], "overall": o}
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
