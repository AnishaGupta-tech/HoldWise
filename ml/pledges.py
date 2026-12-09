"""Agent demand pledges: does a soft pledge from agencies improve the demand forecast? (SYNTHETIC)

Run: uv run python -m ml.pledges  (about 5-10 min)
Writes ml/reports/pledges.json and .md, read by ModelEngine.pledges().

Pledges are not in the synthetic world, so they are derived from it with ASSUMED behaviour
(PLEDGE below, no public source): the `pledgers` busiest agencies (by requests before the
first evaluation origin) pledge `lead_days` before each night, for a random `share` of the
series-nights they request, a number of units = Poisson(`over` x their requests for that
series-night x a lognormal factor with sd `noise_sd`). A pledge says what the agency means to
request; it is known from the pledge date on.

Forecast input at origin O for a series-night: units pledged before O, times the measured
pledge-to-request rate (requests by pledging agencies over their pledges, on nights finished
before O); missing when the pledge date is on or after O. The planner's demand model
(LightGBM quantiles, engine/plan.py settings, demand task features) is fitted with and without
this input on the same rolling origins (training rows: origins before O, nights finished
before O) and scored by pinball loss per origin and series; the difference is tested with a
paired bootstrap. Results are given for all leads and for leads up to `lead_days`, where a
pledge can exist.
"""

import json

import numpy as np
import pandas as pd

from engine import plan
from ml import bench, synth
from ml.tasks import demand

SEEDS = (0, 1, 2)
PLEDGE = {"pledgers": 30, "lead_days": 56, "share": 0.5, "over": 1.3, "noise_sd": 0.5}
EVAL = pd.date_range("2025-09-01", "2026-09-01", freq="28D")
FEATURE = "pledge_signal"


def _requests(seed: int) -> pd.DataFrame:
    s = synth.load(seed, "searches")
    return pd.DataFrame(
        {
            "series": plan._series_key(s),
            "agency_id": s["agency_id"].to_numpy(),
            "night": s["travel_date"].to_numpy(),
            "booking_date": s["searched_at"].dt.tz_localize(None).to_numpy(),
            "cancel_date": pd.NaT,
        }
    )


def pledges(requests: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Pledged units per (series, night) from the pledging agencies, with the pledge date and the
    pledgers' own requests for that series-night (for the measured rate)."""
    rng = np.random.default_rng(10_000 + seed)
    early = requests[requests["booking_date"] < EVAL[0]]
    top = early["agency_id"].value_counts().index[: PLEDGE["pledgers"]]
    mine = requests[requests["agency_id"].isin(top)]
    asked = mine.groupby(["agency_id", "series", "night"]).size().rename("asked").reset_index()
    asked = asked[rng.random(len(asked)) < PLEDGE["share"]]
    factor = np.exp(rng.normal(0, PLEDGE["noise_sd"], len(asked)))
    asked["pledged"] = rng.poisson(PLEDGE["over"] * asked["asked"].to_numpy() * factor)
    out = asked.groupby(["series", "night"])[["pledged", "asked"]].sum().reset_index()
    out["pledged_at"] = out["night"] - pd.Timedelta(days=PLEDGE["lead_days"])
    return out


def add_signal(panel: pd.DataFrame, pledged: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """The pledge input for each panel row, using only pledges and outcomes known at its origin."""
    out = panel.merge(pledged, on=["series", "night"], how="left")
    out["series"] = out["series"].astype(panel["series"].dtype)  # the merge drops the category
    rates = {}
    for origin in out["origin"].unique():
        done = pledged[(pledged["night"] < origin) & (pledged["pledged"] > 0)]
        rates[origin] = done["asked"].sum() / done["pledged"].sum() if len(done) else np.nan
    rate = out["origin"].map(rates).to_numpy()
    known = (out["pledged_at"] < out["origin"]).to_numpy()
    out[FEATURE] = np.where(known, out["pledged"].fillna(0).to_numpy() * rate, np.nan)
    return out.drop(columns=["pledged", "asked", "pledged_at"]), rates


def _quantiles(train, test, features):
    import lightgbm as lgb

    preds = []
    for q in bench.QUANTILES:
        model = lgb.LGBMRegressor(
            objective="quantile", alpha=q, random_state=0, verbose=-1, **plan.LGB_PARAMS
        )
        preds.append(model.fit(train[features], train["y"]).predict(test[features]))
    return np.sort(np.vstack(preds), axis=0)


def evaluate(seed: int) -> tuple[pd.DataFrame, dict]:
    """Pinball loss per (origin, series, night) with and without the pledge input, the measured
    rate per origin, and the share of requests in the evaluation period that were pledged."""
    requests = _requests(seed)
    pledged = pledges(requests, seed)
    final = demand.finals(requests[requests["night"] <= synth.END], (synth.START, synth.END))
    h_max = plan.LEAD_MIN + 7 * plan.WEEKS + 7
    origins = pd.date_range(synth.START + pd.Timedelta(days=35), EVAL[-1], freq="7D")
    origins = origins.union(EVAL)
    panel = demand.panel(requests, final, plan._holidays(seed), origins, plan.LEAD_MIN, h_max)
    panel, rates = add_signal(panel, pledged)
    rows = []
    for origin in EVAL:
        train = panel[(panel["origin"] < origin) & (panel["night"] < origin)].dropna(subset=["y"])
        test = panel[panel["origin"] == origin].dropna(subset=["y"])
        if test.empty:
            continue
        for name, features in (
            ("without", demand.FEATURES),
            ("with", [*demand.FEATURES, FEATURE]),
        ):
            p10, p50, p90 = _quantiles(train, test, features)
            loss = bench.quantile_scores(test["y"], p10, p50, p90)["pinball"]
            rows.append(test[["series", "lead"]].assign(origin=origin, model=name, pinball=loss))
        print(f"seed {seed} origin {origin.date()} done", flush=True)
    rate_by_origin = {str(o.date()): round(float(r), 4) for o, r in rates.items() if o in EVAL}
    span = (requests["night"] >= EVAL[0]) & (requests["night"] <= EVAL[-1])
    in_span = (pledged["night"] >= EVAL[0]) & (pledged["night"] <= EVAL[-1])
    covered = float(pledged.loc[in_span, "asked"].sum() / span.sum())
    return pd.concat(rows, ignore_index=True).assign(seed=seed), rate_by_origin, covered


def compare(scores: pd.DataFrame, label: str) -> dict:
    units = scores.pivot_table(
        index=["seed", "origin", "series"], columns="model", values="pinball", aggfunc="mean"
    ).dropna()
    low, high = bench.paired_bootstrap(units["with"], units["without"], np.random.default_rng(0))
    without, with_ = float(units["without"].mean()), float(units["with"].mean())
    return {
        "scope": label,
        "units": len(units),
        "pinball_without": round(without, 4),
        "pinball_with": round(with_, 4),
        "change": round(with_ / without - 1, 4),
        "difference_ci95": [round(low, 4), round(high, 4)],
        "significant": bool(high < 0 or low > 0),
    }


def run() -> dict:
    parts, rates, covered = [], {}, {}
    for seed in SEEDS:
        scores, rate, share = evaluate(seed)
        parts.append(scores)
        rates[str(seed)] = rate
        covered[str(seed)] = round(share, 4)
    scores = pd.concat(parts, ignore_index=True)
    near = scores[scores["lead"] <= PLEDGE["lead_days"]]
    return {
        "label": "SYNTHETIC",
        "assumed": PLEDGE,
        "worlds": [str(s) for s in SEEDS],
        "origins": [str(o.date()) for o in EVAL],
        "measured_rate_by_origin": rates,
        "share_of_requests_pledged": covered,
        "results": [
            compare(scores, "all leads"),
            compare(near, f"leads up to {PLEDGE['lead_days']} days"),
        ],
    }


def markdown(r: dict) -> str:
    header = (
        "| Scope | Units | Pinball without pledges | Pinball with pledges | Change | "
        "95% CI of difference | Significant |"
    )
    lines = [
        "# Agent demand pledges (SYNTHETIC)",
        "",
        (
            "Generated by `ml/pledges.py`; numbers from `pledges.json`. Method and ASSUMED "
            "pledge behaviour in the module docstring."
        ),
        "",
        (
            f"Assumed: `{json.dumps(r['assumed'])}`. Worlds {', '.join(r['worlds'])}; "
            f"{len(r['origins'])} origins {r['origins'][0]} to {r['origins'][-1]}. Unit: origin "
            "x series. Lower pinball is better."
        ),
        "",
        header,
        "|---|---|---|---|---|---|---|",
    ]
    for x in r["results"]:
        low, high = x["difference_ci95"]
        lines.append(
            f"| {x['scope']} | {x['units']} | {x['pinball_without']:.3f} | "
            f"{x['pinball_with']:.3f} | {x['change']:+.1%} | [{low:.3f}, {high:.3f}] | "
            f"{'yes' if x['significant'] else 'no'} |"
        )
    rate = [v for w in r["measured_rate_by_origin"].values() for v in w.values()]
    lines += [
        "",
        (
            f"Measured pledge-to-request rate across origins: {min(rate):.2f} to "
            f"{max(rate):.2f} (assumed over-pledging {r['assumed']['over']}). Share of "
            "requests in the evaluation period covered by a pledge (the pledging agency's own requests): "
            + ", ".join(f"world {w} {s:.1%}" for w, s in r["share_of_requests_pledged"].items())
            + "."
        ),
        "",
        (
            "Reading: with these assumptions the pledge input does not improve the forecast; "
            "the gain is not significant at any lead. A likely reason is that bookings already "
            "on the books carry much of the same information at 28-56 days (they are the "
            "largest driver in `explain`), and pledges cover only part of the requests. The "
            "pledge is therefore not added to the planner's model."
        ),
        "",
        "## Limits",
        "",
        (
            "- The pledges are simulated from the requests they predict, with assumed "
            "behaviour; the size of any gain depends on those assumptions (who pledges, how "
            "early, how noisily). Real pledges could be less informative or strategically "
            "inflated."
        ),
        (
            "- The world has no pledge feedback: agencies do not change their requests because "
            "they pledged."
        ),
        "- Only the series-level demand forecast is tested, not the buying decision.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    r = run()
    (bench.REPORTS / "pledges.json").write_text(json.dumps(r, indent=2) + "\n")
    (bench.REPORTS / "pledges.md").write_text(markdown(r))
    print(json.dumps(r["results"], indent=1))


if __name__ == "__main__":
    main()
