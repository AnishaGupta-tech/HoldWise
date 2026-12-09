"""Track record: how the plans' forecasts and profits compared with what happened.

Run: uv run python -m engine.track_record  (after engine.backtest and engine.real_backtest)
Writes ml/reports/track_record.json and .md, read by ModelEngine.track_record().

1. Forecasts (SYNTHETIC): for each world (seeds 0-2) and planning date in engine.backtest, the
   planner's nightly net-demand band (plan.build_lots, which uses only data known at the
   planning date) against the demand path that occurred (backtest.true_demand). Per
   destination and per week ahead: p10-p90 coverage, bias (sum of p50 minus actual over sum of
   actual) and WAPE (sum of |p50 - actual| over sum of actual).
2. Profits: planned expected profit against the outcome, per plan of the chosen policy.
   SYNTHETIC: allocation_synthetic.json (true expected profit over 300 draws of the generating
   process, and the profit on the path that occurred). REAL DATA: allocation_real_hotels.json
   (Portugal hotels, contract terms ASSUMED), planned against realised profit.
The forecast target is the one the demand task uses: p10-p90 coverage 75-85%.
"""

import json

import numpy as np
import pandas as pd

from engine import backtest, plan
from ml import bench

SEEDS = (0, 1, 2)
COVERAGE_TARGET = (0.75, 0.85)
BIAS_LIMIT = 0.10  # absolute bias that still counts as on target


def _scores(frame: pd.DataFrame) -> dict:
    actual = frame["actual"].sum()
    return {
        "lot_nights": len(frame),
        "coverage_p10_p90": round(float(frame["inside"].mean()), 4),
        "bias": round(float((frame["p50"] - frame["actual"]).sum() / actual), 4),
        "wape": round(float((frame["p50"] - frame["actual"]).abs().sum() / actual), 4),
    }


def forecast_frame() -> pd.DataFrame:
    """One row per lot-night: world, planning date, destination, week ahead, band, actual."""
    parts = []
    for seed in SEEDS:
        for origin in backtest.ORIGINS:
            lots = plan.build_lots(seed, origin)
            _, actual, _ = backtest.true_demand(seed, lots, 1)
            table = lots.table
            weeks_ahead = ((table["week"] - origin).dt.days // 7).to_numpy()
            parts.append(
                pd.DataFrame(
                    {
                        "seed": seed,
                        "origin": str(origin.date()),
                        "destination": np.repeat(table["destination"].to_numpy(), 7),
                        "product_type": np.repeat(table["product_type"].to_numpy(), 7),
                        "weeks_ahead": np.repeat(weeks_ahead, 7),
                        "p10": lots.p10.ravel(),
                        "p50": lots.p50.ravel(),
                        "p90": lots.p90.ravel(),
                        "actual": actual[0].ravel(),
                    }
                )
            )
            print(f"seed {seed} origin {origin.date()} done", flush=True)
    frame = pd.concat(parts, ignore_index=True).dropna(subset=["p50"])
    frame["inside"] = (frame["actual"] >= frame["p10"]) & (frame["actual"] <= frame["p90"])
    return frame


def profit_record() -> dict:
    synthetic = json.loads((bench.REPORTS / "allocation_synthetic.json").read_text())
    chosen = synthetic["decision"]["chosen"]
    plans = [
        {
            "world": str(u["seed"]),
            "origin": u["origin"],
            "planned_expected_profit": round(u["planned_expected_profit"], 2),
            "true_expected_profit": round(u["true_expected_incremental_profit"], 2),
            "actual_path_profit": round(u["actual_path_profit"], 2),
        }
        for u in synthetic["by_unit"]
        if u["model"] == chosen
    ]
    real = json.loads((bench.REPORTS / "allocation_real_hotels.json").read_text())
    real_chosen = real["decision"]["chosen"]
    real_plans = []  # planned profit is per plan (both hotels); realised is per hotel
    rows = [u for u in real["by_unit"] if u["model"] == real_chosen]
    for origin in sorted({u["origin"] for u in rows}):
        mine = [u for u in rows if u["origin"] == origin]
        real_plans.append(
            {
                "origin": origin,
                "hotels": [u["series"] for u in mine],
                "planned_expected_profit": round(mine[0]["planned_expected_profit_plan"], 2),
                "realised_profit": round(sum(u["realised_profit"] for u in mine), 2),
                "forecast_coverage_p10_p90": {
                    u["series"]: round(u["forecast_coverage_p10_p90"], 4) for u in mine
                },
            }
        )

    def ratio(rows, key):
        planned = sum(r["planned_expected_profit"] for r in rows)
        return round(sum(r[key] for r in rows) / planned, 4) if planned else None

    return {
        "synthetic": {
            "label": "SYNTHETIC",
            "policy": chosen,
            "plans": plans,
            "true_over_planned": ratio(plans, "true_expected_profit"),
            "actual_over_planned": ratio(plans, "actual_path_profit"),
            "plans_with_actual_below_planned": sum(
                r["actual_path_profit"] < r["planned_expected_profit"] for r in plans
            ),
        },
        "real_hotels": {
            "label": "REAL DATA (Portugal hotels; contract terms ASSUMED)",
            "policy": real_chosen,
            "currency": "EUR",
            "plans": real_plans,
            "realised_over_planned": ratio(real_plans, "realised_profit"),
            "plans_with_realised_below_planned": sum(
                r["realised_profit"] < r["planned_expected_profit"] for r in real_plans
            ),
        },
    }


def build() -> dict:
    frame = forecast_frame()
    by_destination = []
    for destination, part in frame.groupby("destination"):
        s = _scores(part)
        s["on_target"] = bool(
            COVERAGE_TARGET[0] <= s["coverage_p10_p90"] <= COVERAGE_TARGET[1]
            and abs(s["bias"]) <= BIAS_LIMIT
        )
        by_destination.append({"destination": destination, **s})
    return {
        "data": "synthetic and real data, labelled per section",
        "forecasts": {
            "label": "SYNTHETIC",
            "worlds": [str(s) for s in SEEDS],
            "origins": [str(o.date()) for o in backtest.ORIGINS],
            "target": {
                "coverage_p10_p90": list(COVERAGE_TARGET),
                "abs_bias_at_most": BIAS_LIMIT,
            },
            "overall": _scores(frame),
            "by_destination": by_destination,
            "by_weeks_ahead": [
                {"weeks_ahead": int(w), **_scores(part)} for w, part in frame.groupby("weeks_ahead")
            ],
            "by_origin": [
                {"world": str(s), "origin": o, **_scores(part)}
                for (s, o), part in frame.groupby(["seed", "origin"])
            ],
        },
        "profits": profit_record(),
    }


def markdown(report: dict) -> str:
    f, p = report["forecasts"], report["profits"]
    lines = [
        "# Track record",
        "",
        "Generated by `engine/track_record.py`; numbers from `track_record.json`.",
        "",
        "## Forecasts (SYNTHETIC)",
        "",
        (
            f"Worlds {', '.join(f['worlds'])}; planning dates {', '.join(f['origins'])}. Planner's "
            "nightly net-demand band against the path that occurred. Target: p10-p90 coverage "
            f"{f['target']['coverage_p10_p90'][0]:.0%}-{f['target']['coverage_p10_p90'][1]:.0%}, "
            f"absolute bias at most {f['target']['abs_bias_at_most']:.0%}."
        ),
        "",
        "| Destination | Lot-nights | Coverage p10-p90 | Bias | WAPE | On target |",
        "|---|---|---|---|---|---|",
        *[
            f"| {d['destination']} | {d['lot_nights']} | {d['coverage_p10_p90']:.1%} | "
            f"{d['bias']:+.1%} | {d['wape']:.1%} | {'yes' if d['on_target'] else 'no'} |"
            for d in f["by_destination"]
        ],
        (
            f"| all | {f['overall']['lot_nights']} | {f['overall']['coverage_p10_p90']:.1%} | "
            f"{f['overall']['bias']:+.1%} | {f['overall']['wape']:.1%} | |"
        ),
        "",
        "| Weeks ahead | Coverage p10-p90 | Bias | WAPE |",
        "|---|---|---|---|",
        *[
            f"| {w['weeks_ahead']} | {w['coverage_p10_p90']:.1%} | {w['bias']:+.1%} | "
            f"{w['wape']:.1%} |"
            for w in f["by_weeks_ahead"]
        ],
        "",
        "## Profits",
        "",
        (
            f"SYNTHETIC, policy `{p['synthetic']['policy']}`: true expected profit / planned = "
            f"{p['synthetic']['true_over_planned']:.3f}; profit on the path that occurred / planned "
            f"= {p['synthetic']['actual_over_planned']:.3f}; "
            f"{p['synthetic']['plans_with_actual_below_planned']} of {len(p['synthetic']['plans'])} "
            "plans earned less than planned on the path that occurred."
        ),
        "",
        (
            f"REAL DATA (Portugal hotels, contract terms ASSUMED, EUR), policy "
            f"`{p['real_hotels']['policy']}`: realised / planned = "
            f"{p['real_hotels']['realised_over_planned']:.3f}; "
            f"{p['real_hotels']['plans_with_realised_below_planned']} of "
            f"{len(p['real_hotels']['plans'])} plans realised less than planned."
        ),
        "",
        "## Limits",
        "",
        (
            "- Forecast accuracy here is on synthetic worlds; real-data forecast accuracy is in "
            "demand_hotel.md and demand_air.md."
        ),
        (
            "- Six planning dates (three worlds x two dates) is a short record; a capital-autonomy "
            "gate should require a longer live record on TBO data before relaxing approvals."
        ),
        (
            "- Real-hotel profits use ASSUMED contract terms; only demand, pace, cancellations and "
            "rates are real."
        ),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    report = build()
    (bench.REPORTS / "track_record.json").write_text(json.dumps(report, indent=2) + "\n")
    (bench.REPORTS / "track_record.md").write_text(markdown(report))
    print(json.dumps(report["forecasts"]["overall"]))


if __name__ == "__main__":
    main()
