"""Price sensitivity comparison on SYNTHETIC data, where each product's true elasticity is known.

Run: uv run python -m ml.tasks.elasticity

Demand signal: requests per product and travel date. In the synthetic world every request is a
search, including refused ones, so requests measure demand rather than capped sales. Price: the
price offered for that date. The synthetic pricing rule raises prices in high season, so price
and demand move together for reasons other than price: the confounding seen in the real hotel
data (monthly rate vs rooms sold correlation 0.78 and 0.63, ml/reports/eda.json).

Candidates (simplest first):
  loglog_naive     log demand on log price, per product, no controls
  loglog_controls  the same with month, weekday, holiday and trend controls
  dml              double machine learning (partialling out, 5-fold cross-fitting, LightGBM
                   nuisance models on the same controls)
"""

import json

import numpy as np
import pandas as pd

from ml import bench, pipeline, synth

ORDER = ["loglog_naive", "loglog_controls", "dml"]
SEEDS = (0, 1, 2)


def panel(seed: int) -> pd.DataFrame:
    columns = ["product_key", "travel_date", "price", "true_demand", "elasticity"]
    frame = synth.load(seed, "truth")[columns].copy()
    events = synth.load(seed, "events")
    holidays = events.loc[events["kind"] == "public_holiday", "starts_on"]
    near = np.zeros(len(frame), bool)
    for day in holidays:
        near |= (frame["travel_date"] - day).abs().dt.days.to_numpy() <= 2
    frame["holiday"] = near.astype(int)
    frame["month"] = frame["travel_date"].dt.month
    frame["dow"] = frame["travel_date"].dt.day_of_week
    frame["trend"] = (frame["travel_date"] - frame["travel_date"].min()).dt.days / 365.25
    frame["log_q"] = np.log1p(frame["true_demand"])  # requests = demand in the synthetic world
    frame["log_p"] = np.log(frame["price"])
    return frame


def controls(frame: pd.DataFrame) -> np.ndarray:
    dummies = pd.get_dummies(frame[["month", "dow"]].astype(str), drop_first=True, dtype=float)
    return np.column_stack([np.ones(len(frame)), dummies, frame["holiday"], frame["trend"]])


def loglog_naive(frame) -> float:
    x = np.column_stack([np.ones(len(frame)), frame["log_p"]])
    return float(np.linalg.lstsq(x, frame["log_q"], rcond=None)[0][1])


def loglog_controls(frame) -> float:
    x = np.column_stack([frame["log_p"], controls(frame)])
    return float(np.linalg.lstsq(x, frame["log_q"], rcond=None)[0][0])


def dml(frame, folds: int = 5) -> float:
    import lightgbm as lgb

    x = frame[["month", "dow", "holiday", "trend"]].to_numpy()
    y, d = frame["log_q"].to_numpy(), frame["log_p"].to_numpy()
    fold = np.random.default_rng(0).integers(0, folds, len(frame))
    y_res, d_res = np.empty(len(y)), np.empty(len(d))
    for k in range(folds):
        train, test = fold != k, fold == k
        for target, out in ((y, y_res), (d, d_res)):
            model = lgb.LGBMRegressor(
                n_estimators=300, learning_rate=0.05, num_leaves=15, random_state=0, verbose=-1
            )
            model.fit(x[train], target[train])
            out[test] = target[test] - model.predict(x[test])
    return float((d_res @ y_res) / (d_res @ d_res))


def run() -> dict:
    methods = {"loglog_naive": loglog_naive, "loglog_controls": loglog_controls, "dml": dml}
    rows, seconds = [], {}
    for seed in SEEDS:
        for product, part in panel(seed).groupby("product_key"):
            true = float(part["elasticity"].iloc[0])
            for name, method in methods.items():
                with bench.timer(seconds, name):
                    estimate = method(part)
                rows.append(
                    {
                        "model": name,
                        "seed": seed,
                        "series": product,
                        "product_type": "air" if product.startswith("A-") else "hotel",
                        "estimate": estimate,
                        "true": true,
                        "abs_error": abs(estimate - true),
                        "error": estimate - true,
                    }
                )
        print(f"elasticity: seed {seed} done", flush=True)
    scores = pd.DataFrame(rows)
    unit = ["seed", "series"]
    overall = {}
    for name in ORDER:
        part = scores[scores["model"] == name]
        overall[name] = {
            "mean": float(part["abs_error"].mean()),
            "sd_across_units": float(part["abs_error"].std(ddof=1)),
            "mean_bias": float(part["error"].mean()),
            "share_within_0_2_of_truth": float((part["abs_error"] <= 0.2).mean()),
        }
    by_type = {
        m: {
            str(k): float(v)
            for k, v in scores[scores["model"] == m]
            .groupby("product_type")["abs_error"]
            .mean()
            .items()
        }
        for m in ORDER
    }
    return {
        "task": "elasticity_synthetic",
        "synthetic": True,
        "deciding_metric": "absolute error of the estimated elasticity against the true value",
        "unit_of_comparison": unit,
        "seeds": list(SEEDS),
        "overall": overall,
        "by_segment": {"product_type": by_type},
        "estimates": scores.to_dict("records"),
        "seconds": seconds,
        "decision": pipeline.select(
            "elasticity",
            "synthetic",
            scores,
            "abs_error",
            unit,
            ORDER,
            pipeline.fingerprint(
                *(panel(seed)[["product_key", "price", "true_demand"]] for seed in SEEDS)
            ),
            True,
            "absolute error of the estimated elasticity against the true value",
        ),
    }


def main() -> None:
    report = run()
    d, o = report["decision"], report["overall"]
    reason = (
        "Without controls, log-log regression has mean bias "
        f"{o['loglog_naive']['mean_bias']:+.2f}, because high-season prices coincide with high "
        f"demand. With calendar controls the mean bias is {o['loglog_controls']['mean_bias']:+.2f};"
        f" with DML it is {o['dml']['mean_bias']:+.2f}. Chosen by the rule: `{d['chosen']}`. "
        "Here the confounding runs through calendar effects that a linear model represents "
        "exactly, which suits plain regression with controls; DML helps when the form of the "
        "confounding is unknown."
    )
    text = bench.note(
        "elasticity_synthetic",
        "How much does demand fall when the price rises 1%? The price engine and the "
        "optimiser's price grid depend on it.",
        "SYNTHETIC worlds seeds 0, 1, 2 (`ml/synth.py`): 17 products each, three years of daily "
        "requests and prices; true elasticities drawn per product (hotel -1.8 to -0.8, air -1.4 "
        "to -0.6).",
        "Absolute error of the estimated elasticity against the true value, per product and "
        "seed (51 units).",
        report,
        reason,
        [
            (
                "Synthetic only: no public dataset found has prices set by a known rule with known "
                "elasticity, so real price effects are not measured here."
            ),
            (
                "Demand is observed through all requests, including refused ones; with sales only, "
                "sold-out correction would be needed first."
            ),
            (
                "The synthetic pricing rule depends only on calendar effects. Real pricing may react "
                "to signals the analyst cannot see, which no method here can adjust for."
            ),
        ],
    )
    bench.write(
        "elasticity_synthetic", report, text.replace("elasticity_synthetic.py", "elasticity.py")
    )
    print(json.dumps({"overall": o, "decision": d}, indent=1))


if __name__ == "__main__":
    main()
