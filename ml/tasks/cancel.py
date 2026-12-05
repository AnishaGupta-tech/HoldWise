"""Cancellation probability comparison on real hotel bookings.

Run: uv run python -m ml.tasks.cancel

Rolling origins every quarter. Train on bookings whose stay has ended before the origin (so the
outcome is known); test on bookings made in the three months after the origin. Inputs are the
booking-time columns from `ml/data/hotel.py` (outcome and post-booking columns blocked; `country`
and `deposit_type` held out, with an ablation reported separately).
"""

import json

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

from ml import bench
from ml.data import hotel

ORIGINS = pd.date_range("2016-01-01", "2017-01-01", freq="QS")
ORDER = ["logistic", "lightgbm", "catboost"]
CATEGORICAL = [
    "hotel",
    "arrival_date_month",
    "meal",
    "market_segment",
    "distribution_channel",
    "reserved_room_type",
    "customer_type",
    "agent",
    "company",
    "country",
    "deposit_type",
]
GRIDS = {
    "logistic": [{"C": 0.1}, {"C": 1.0}, {"C": 10.0}],
    "lightgbm": [
        {"num_leaves": 15, "learning_rate": 0.05, "n_estimators": 300},
        {"num_leaves": 31, "learning_rate": 0.05, "n_estimators": 500},
        {"num_leaves": 63, "learning_rate": 0.03, "n_estimators": 800},
    ],
    "catboost": [{"depth": 4}, {"depth": 6}, {"depth": 8}],
}


def features(frame: pd.DataFrame, include_suspect: bool) -> pd.DataFrame:
    x = hotel.booking_time_features(frame, include_suspect=include_suspect)
    x = x.drop(columns=["arrival_date_year"])  # calendar year does not carry to future years
    for column in CATEGORICAL:
        if column in x:
            x[column] = x[column].astype(object).fillna("none").astype(str)
    x["flag_no_guests"] = x["flag_no_guests"].astype(int)
    return x


def fit_predict(model: str, params: dict, x_train, y_train, x_test) -> np.ndarray:
    cats = [c for c in CATEGORICAL if c in x_train]
    if model == "logistic":
        from sklearn.compose import ColumnTransformer
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import OneHotEncoder, StandardScaler

        numeric = [c for c in x_train if c not in cats]
        prep = ColumnTransformer(
            [
                ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=20), cats),
                ("num", make_pipeline(SimpleImputer(), StandardScaler()), numeric),
            ]
        )
        pipe = make_pipeline(prep, LogisticRegression(max_iter=2000, **params))
        return pipe.fit(x_train, y_train).predict_proba(x_test)[:, 1]
    if model == "lightgbm":
        import lightgbm as lgb

        train = x_train.assign(**{c: x_train[c].astype("category") for c in cats})
        test = x_test.copy()
        for c in cats:  # same category codes in train and test
            test[c] = pd.Categorical(test[c], categories=train[c].cat.categories)
        clf = lgb.LGBMClassifier(random_state=0, verbose=-1, **params)
        return clf.fit(train, y_train).predict_proba(test)[:, 1]
    from catboost import CatBoostClassifier

    clf = CatBoostClassifier(
        iterations=500,
        learning_rate=0.05,
        random_seed=0,
        allow_writing_files=False,
        verbose=False,
        cat_features=cats,
        **params,
    )
    return clf.fit(x_train, y_train).predict_proba(x_test)[:, 1]


def calibration_error(y, p, bins: int = 10) -> float:
    """Expected calibration error: share-weighted gap between predicted and observed rates."""
    which = np.clip((p * bins).astype(int), 0, bins - 1)
    return float(
        sum(
            abs(p[which == b].mean() - y[which == b].mean()) * (which == b).mean()
            for b in range(bins)
            if (which == b).any()
        )
    )


def split(frame, origin):
    train = frame[frame["arrival_date"] < origin]
    end = origin + pd.DateOffset(months=3)
    test = frame[(frame["booking_date"] >= origin) & (frame["booking_date"] < end)]
    return train, test


def _predict(model, params, train, test, target, suspect=False):
    p = fit_predict(
        model, params, features(train, suspect), target[train.index], features(test, suspect)
    )
    return np.clip(p, 1e-6, 1 - 1e-6)


def run() -> dict:
    frame = hotel.load()
    target = (frame["reservation_status"] == "Canceled").astype(int)  # no-shows held the room
    tuned, seconds, rows = {}, {}, []
    for i, origin in enumerate(ORIGINS):
        train, test = split(frame, origin)
        y_test = target[test.index].to_numpy()
        if i == 0:
            for model in ORDER:
                losses = [
                    log_loss(y_test, _predict(model, p, train, test, target)) for p in GRIDS[model]
                ]
                tuned[model] = {
                    "chosen": GRIDS[model][int(np.argmin(losses))],
                    "grid_log_loss": losses,
                }
            continue
        lead = pd.cut(test["lead_time"], [-1, 30, 90, 180, 10_000]).astype(str).to_numpy()
        for model in ORDER:
            with bench.timer(seconds, model):
                p = _predict(model, tuned[model]["chosen"], train, test, target)
            for name in test["hotel"].unique():
                m = (test["hotel"] == name).to_numpy()
                rows.append(
                    {
                        "model": model,
                        "fold": str(origin.date()),
                        "series": name,
                        "log_loss": log_loss(y_test[m], p[m], labels=[0, 1]),
                        "brier": brier_score_loss(y_test[m], p[m]),
                        "auc": roc_auc_score(y_test[m], p[m]),
                        "ece": calibration_error(y_test[m], p[m]),
                    }
                )
            for bucket in np.unique(lead):
                m = lead == bucket
                rows.append(
                    {
                        "model": model,
                        "fold": str(origin.date()),
                        "series": "all",
                        "lead_bucket": bucket,
                        "log_loss": log_loss(y_test[m], p[m], labels=[0, 1]),
                    }
                )
        print(f"cancel: scored origin {origin.date()}", flush=True)

    scores = pd.DataFrame(rows)
    by_hotel = scores[scores["series"] != "all"]
    leads = scores[scores["series"] == "all"]
    unit = ["fold", "series"]
    decision = bench.choose(by_hotel, "log_loss", unit, ORDER)

    chosen = decision["chosen"]
    ablation = []
    for origin in ORIGINS[1:]:
        train, test = split(frame, origin)
        y_test = target[test.index].to_numpy()
        params = tuned[chosen]["chosen"]
        ablation.append(
            {
                "fold": str(origin.date()),
                "without": log_loss(y_test, _predict(chosen, params, train, test, target)),
                "with_country_and_deposit_type": log_loss(
                    y_test, _predict(chosen, params, train, test, target, suspect=True)
                ),
            }
        )

    overall = {}
    for model in ORDER:
        part = by_hotel[by_hotel["model"] == model]
        summary = bench.summarise(part, "log_loss", unit)
        summary.update({m: float(part[m].mean()) for m in ("brier", "auc", "ece")})
        overall[model] = summary

    def by(frame_, column):
        return {
            m: {
                str(k): float(v)
                for k, v in frame_[frame_["model"] == m].groupby(column)["log_loss"].mean().items()
            }
            for m in ORDER
        }

    return {
        "task": "cancel_hotel",
        "synthetic": False,
        "deciding_metric": "log loss of cancellation probability (per fold and hotel)",
        "target": "reservation_status == Canceled (no-shows are not cancellations)",
        "tuning_fold": str(ORIGINS[0].date()),
        "folds_scored": [str(o.date()) for o in ORIGINS[1:]],
        "tuning": tuned,
        "overall": overall,
        "by_segment": {"series": by(by_hotel, "series"), "lead_bucket": by(leads, "lead_bucket")},
        "seconds": seconds,
        "decision": decision,
        "ablation_suspect_columns": ablation,
    }


LIMITS = [
    "Two hotels in Portugal, 2015-17. Agency and channel mix at TBO will differ.",
    (
        "Test bookings made late in the data whose stay falls after Aug 2017 are absent, so the last "
        "folds under-represent long lead times."
    ),
    "Equal tuning effort: a 3-point grid per model on the tuning fold.",
    (
        "`country` and `deposit_type` stay out of the chosen model until it is shown how they were "
        "recorded; the ablation measures what they would add."
    ),
]


def main() -> None:
    report = run()
    d = report["decision"]
    abl = pd.DataFrame(report["ablation_suspect_columns"])
    change = abl["with_country_and_deposit_type"].mean() / abl["without"].mean() - 1
    reason = (
        f"`{d['best']}` had the lowest log loss; `{d['chosen']}` is chosen by the rule. "
        f"Its calibration error (ECE) is {report['overall'][d['chosen']]['ece']:.3f}. "
        f"Adding `country` and `deposit_type` changes its log loss by {change:+.1%} on average; "
        "they remain excluded until their recording time is confirmed."
    )
    text = bench.note(
        "cancel_hotel",
        "What is the probability that a booking will be cancelled, given what is known when it "
        "is made? The optimiser uses the probability directly, so calibration matters most.",
        "Portugal hotel bookings (Antonio et al.), booking-time columns only. Quarterly origins "
        "Apr 2016 to Jan 2017 scored; Jan 2016 used for tuning only.",
        "Log loss (lower is better), averaged per fold and hotel. Brier, AUC and ECE reported.",
        report,
        reason,
        LIMITS,
    )
    bench.write("cancel_hotel", report, text.replace("cancel_hotel.py", "cancel.py"))
    print(json.dumps(report["overall"], indent=1))
    print(d, abl.to_dict("records"))


if __name__ == "__main__":
    main()
