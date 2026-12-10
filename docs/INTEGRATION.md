# Integration

## Sign-in and roles

| Role | Can |
|---|---|
| viewer | Read portfolio, positions, radar, ledger |
| buyer | Also run allocations |
| approver | Also record decisions |

Passwords are stored as scrypt hashes and tokens as SHA-256 digests. Five failures for the same name from the same caller lock that pair for 15 minutes. The decision ledger takes the actor from the session. A TBO deployment would replace this with its own single sign-on.

## TBO Holidays Hotel API

Source: [Hotel API 7.0, revision dated Feb 2018](https://api.tbotechnology.in/pdf/TBOHolidays_HotelAPI_v7.pdf). It may not be the current version. We have no credentials and have not called TBO. The adapter in `backend/app/tbo/` is tested only against our mock.

| Method | Used for |
|---|---|
| `HotelBookingDetailBasedOnDate` | Booking ids by booking date, at most 60 days per request (p65) |
| `HotelBookingDetail` | Stay dates, status, fare, free-cancellation deadline (pp61-64) |
| `HotelCancellationPolicy` | `LastCancellationDeadline` (p34) |
| `AvailabilityandPricing` | Whether the price changed before commitment |

The adapter sends no booking or cancellation calls and does not read guest details.

Gaps found while building:

- We found no field giving the date a booking was cancelled. Booking pace needs it.
- The list method has no stay dates, so history needs one detail call per booking.
- Searches, sold-outs and look-to-book are not covered by these methods.
- The air interface is not built.

```bash
make mock    # mock service on :8100, invented bookings
```

## Assistants (Model Context Protocol)

Nineteen tools: portfolio, position, opportunities, allocation plan, decision ledger, position monitor, disruption stress test, contract terms, supplier-offer evaluation, offer comparison, negotiation brief, price grid, release advice, forecast explanation, direct-contract candidates, sensitivity, past events, fare outlook, track record. None records a decision or changes data. The token's role applies; all but the first five need `ENGINE=model`.

```bash
make user NAME=assistant ROLE=viewer
make token NAME=assistant
```

Client configuration:

```json
{
  "mcpServers": {
    "inventory-desk": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/prebuy-iq", "python", "-m", "app.mcp_server"],
      "env": { "PYTHONPATH": "backend", "INVENTORY_TOKEN": "paste-token-here" }
    }
  }
}
```

## Model engine (Track A)

`engine/service.py`, class `ModelEngine`. Every method returns a JSON-serialisable dict (or a
list of dicts) with ISO date strings and a `source` field: `"synthetic"` (simulated world),
`"uploaded"` (after `rebuild`) or `"reports"` (leaderboards). Money is INR in the synthetic
world and the uploaded currency after `rebuild`. Rebuild the inputs with:

```bash
for s in 0 1 2; do uv run python -m ml.synth $s; done
uv run python -m engine.backtest          # writes data/processed/engine/plan_seed0.parquet
```

| Method | Input | Output (main fields) |
|---|---|---|
| `portfolio()` | none | `source, as_of, budget, capital, incremental_profit, downside, positions[]` (Position as in contracts/api.yaml, plus `product_key` and `week_start`, the keys `evaluate_offer` takes) |
| `position(position_id)` | lot id | `source, position, pace[]`; each pace point `days_before, booked` (units on the books, filled up to the as-of date) `, forecast {p10,p50,p90}` (from the as-of date on) |
| `opportunities(product)` | `"hotel"` or `"air"` | `source, product, cells[] {destination, week_start, pressure, sellout_risk}` |
| `allocate(budget, time_limit=8)` | budget | `source, method, budget, capital, incremental_profit, selected[], left_out[], risk_limit, downside, binding[], lines[] {position_id, instrument, units, price_multiplier, capital, incremental_profit}, frontier[], solver {status, cut_short, mip_gap, time_limit_seconds, seconds}` |
| `replay()` | none | `source, seed, planning_date, note, weeks[] {week_start, events[] {destination, kind, announced_at}, policies {<policy>: {cumulative_profit, units_held, units_released, units_unsold, capital_committed, releases_due_next_2_weeks}}}` |
| `models()` | none | `source: "reports", rule, tasks[] {key, source ("real data" or "synthetic"), task, dataset, deciding_metric, higher_is_better, units_scored, coverage_target, coverage_guard, rule_choice, best, champion {model, mean, since_fingerprint}, previous_champion, promotion, models[] {name, mean, sd_across_units, gap_vs_best_pct, diff_vs_best_ci95, significantly_worse, eligible, coverage_p10_p90}, data_fingerprint, seed, reason, limits[]}` |
| `stress(destination, starts_on, ends_on, demand_shock, kind="disruption")` | `demand_shock` is a multiplier: 0.6 = 40% less demand on the nights in the window | `source, event, as_of, lots_hit[], exposed_capital, positions[] {id, product, destination, week_start, units, affected, expected_profit_before/after, profit_p50_before/after, prob_loss_before/after, release_by, recommended_action ("release" / "hold" / "resell"), release_units, reason}, portfolio_before/after {expected_profit, profit_p50, prob_loss, cvar95_loss}, cvar95_change, seconds` |
| `term_value(position_id)` | lot id | `source, position_id, week_start, qty_per_night, price_multiplier, chosen {instrument, release_days_before}, options[] {instrument, modelled, unit_cost, release_days_before, release_by, cancellation_terms, pay_share_upfront, current_terms, expected_profit, profit_p50, prob_loss, cvar95_loss, value_vs_chosen}, assumptions` (hotel lots: a modelled `direct_contract` row that also carries `min_take_share`; air lots and uploads without direct terms: listed as not modelled) |
| `direct_contract_candidates()` | none | `source, synthetic, candidates[] {position_id, product_key, destination, week_start, current_instrument, current_expected_profit, current_cvar95_loss, direct_qty_per_night, direct_unit_cost, min_take_units, direct_capital, direct_expected_profit, direct_profit_p50, direct_prob_loss, direct_cvar95_loss, gain, break_even_unit_cost}, lots_checked, terms {cost_share, min_take_share, refund_after_release, pay_share_upfront}, note, assumptions, seconds`. Hotel lots where a direct contract (ASSUMED terms, ml/reports/synthetic_assumptions.md) beats the current terms in expected profit, sorted by gain. One lot at a time: budget and CVaR limit not checked. On seed 0, 155 of 156 hotel lots gain; the break-even cost is a median 14% above the assumed cost, and 124 of the 155 raise tail loss |
| `evaluate_offer(week_start, instrument, qty_per_night, unit_cost, product_key=None, destination=None, product_type=None, release_days_before=None, pay_share_upfront=None, price_multiplier=1.0)` | a supplier offer; the lot is found by `product_key` or `destination` + `product_type`, any date in its week | `source, position_id, product_key, destination, product, week_start, instrument, qty_per_night, units, unit_cost, price_multiplier, release_days_before, release_by, refund_after_release, pay_share_upfront, capital, expected_profit, profit_p50, prob_loss, cvar95_loss, value_vs_free_sale, walk_away_unit_cost, target_unit_cost (worst 5% breaks even against free sale; never above walk-away; equals `negotiation`'s target_price), verdict (take/decline), plan_impact {replaces, capital_before, capital_after, budget, within_budget, expected_profit_before, expected_profit_after, cvar95_loss_before, cvar95_loss_after, cvar95_change, risk_limit, within_risk_limit}, scenarios, assumptions`; bad input returns `{source, error}` plus `product_keys`, `weeks` or `instruments` to choose from. If the plan holds a contract on the lot, the offer replaces it in `plan_impact` |
| `evaluate_offers(offers)` | list of 1-12 dicts of `evaluate_offer` arguments | `source, offers[]` (each an `evaluate_offer` result plus `index, chosen`), `chosen[]` (indexes), `before`, `after` (each `capital, expected_profit, profit_p50, prob_loss, cvar95_loss`), `budget, risk_limit, method, seconds`. Every subset is tried, with at most one contract per lot (an offer replaces the plan's contract on its lot); the chosen subset adds the most expected profit within the budget and the CVaR95 limit. More than 12 offers gives `{source, error}` |
| `release_advice(position_id)` | lot id of a held position | `source, position_id, instrument, week_start, booked_to_date, expected_to_date {p10,p50,p90}, release_by, days_to_release, current_units, can_release, recommended_units, release_units, expected_profit_hold, expected_profit_recommended, expected_profit_change, prob_loss_hold, prob_loss_recommended, effective_scenarios, action ("release" / "hold"), reason, method`, plus `note` when the monitor has one. Scenarios are re-weighted by how likely each makes today's bookings; scoring includes the contract's release rule, so "hold" can mean "decide nearer the release date". Not held: `{source, position_id, error}` |
| `sensitivity(position_id=None, changes=None)` | optional lot id; `changes` maps `unit_cost`, `free_sale_cost_share`, `release_days` to lists of relative changes (default each -10% and +10%) | `source, synthetic, position_id, positions, rows[] {parameter, change, label, expected_profit, change_vs_baseline, profit_p50, prob_loss, cvar95_loss}, method, seconds`. Held positions re-scored with one input changed at a time; quantities and prices fixed, so it is not a re-plan (the static table in synthetic_assumptions.md re-plans). Unknown parameter: `{source, error, parameters}`; lot not held: `{source, position_id, error}` |
| `track_record()` | none | `source: "reports", data, forecasts {label: "SYNTHETIC", worlds, origins, target {coverage_p10_p90, abs_bias_at_most}, overall, by_destination[] {destination, lot_nights, coverage_p10_p90, bias, wape, on_target}, by_weeks_ahead[] {weeks_ahead, ...}, by_origin[] {world, origin, ...}}, profits {synthetic {label, policy, plans[] {world, origin, planned_expected_profit, true_expected_profit, actual_path_profit}, true_over_planned, actual_over_planned, plans_with_actual_below_planned}, real_hotels {label, policy, currency, plans[] {origin, hotels, planned_expected_profit, realised_profit, forecast_coverage_p10_p90 {hotel: share}}, realised_over_planned, plans_with_realised_below_planned}}`. Read from ml/reports/track_record.json (build: `uv run python -m engine.track_record`, about 2 min). Missing report: `{source, error}`. For the capital-autonomy gates: `on_target` per destination; overall synthetic coverage 76.4%, bias -0.8%; real hotels realised 0.969 of planned profit |
| `explain(position_id)` | lot id | `source, position_id, product_key, series, week_start, unit ("requests" synthetic, "net units" uploads), average_week, series_forecast_p50, lot_demand_p50, drivers[] {driver (calendar / holidays / level / pace / market), label, effect, effect_share_of_average, direction (up/down/none), features {name: effect}}, text[] (plain sentences, drivers of at least 1% of an average week), method, seconds`. SHAP contributions (LightGBM `pred_contrib`) of the planner's p50 demand model over the lot's 7 nights; they add up to the model's forecast for the series. The lot's own p50 is its share of the series, net of cancellations, calibrated. Unknown lot: `{source, position_id, error}` |
| `risk_events()` | none | `source, synthetic, as_of, events[] {event_id, kind (disruption / festival), name, destination, starts_on, ends_on, days, demand_ratio, demand_change, preset {destination, demand_shock, days, kind}}, destinations[] {destination, weekly_probability, past_disruptions, median_demand_ratio}, method`. Past events announced and ended before the as-of date; `preset.demand_shock` goes straight into `stress`. SYNTHETIC events only; uploads: `events: []` with a `note` |
| `fare_outlook(route)` | route such as `DFW-ORD` (50 US routes) | `source: "real data", data, currency: "USD", route, as_of, horizon_days (7), median_change_p50, share_rising, hint, departures[] {departure_date, days_before, fare, p10, p50, p90, change_p50, hint}, model, seconds`. Fare 7 search days ahead from the chosen fares model (lightgbm_cqr) on the US airfares data: REAL DATA, public, research and education use only, not TBO data. Per-departure hint: buy now / likely to rise / no clear move / likely to fall / wait; overall hint for an air series from the median move (+-3%). Unknown route: `{source, error, routes}` |
| `replan()` | none | `source: "synthetic", label, policies, units[] {world, origin, top_ups, milp_cvar {capital, true_expected_profit, true_cvar95_loss, actual_path_profit}, milp_cvar_weekly_topup {same}, log[] {week, lot_id, option, from_qty, to_qty, extra_capital, reweighted_gain}}, mean_gain_true_expected_profit, gain_ci95, units_with_gain, mean_gain_actual_path`. From ml/reports/replan.json (`uv run python -m engine.replan`, about 15 min). `replay()` now also has the policy `milp_cvar_weekly_topup` in every week. Result: 3 top-ups over 6 plans, mean gain INR +0.01m per plan, not distinguishable from zero; the plan already spends almost all the budget |
| `pledges()` | none | `source: "synthetic", label, assumed {pledgers, lead_days, share, over, noise_sd}, worlds, origins, measured_rate_by_origin {world: {origin: rate}}, share_of_requests_pledged {world: share}, results[] {scope, units, pinball_without, pinball_with, change, difference_ci95, significant}`. From ml/reports/pledges.json (`uv run python -m ml.pledges`, about 3 min). Result: no significant gain at any lead (-0.1% pinball overall), so pledges are not added to the planner's model |
| `negotiation(position_id)` | lot id | `source, position_id, instrument, current_price, target_price, walk_away_price, evidence {target_price, walk_away_price}, ask[] {ask, value, evidence}, risks[], assumptions` (plain text, no markdown) |
| `pricing(position_id)` | lot id | `source, position_id, synthetic, instrument, qty_per_night, list_price, elasticity {estimate, ci95, method, nights}, recommended, grid[] {price_multiplier, price, expected_units, expected_profit, profit_p10, profit_p90}, caution`. Uploads: estimated from units sold against the rate paid (not validated). With no estimate, or one whose 95% interval is not wholly below zero, the response is `{source, position_id, synthetic, error}` plus `elasticity` if estimated, and no price grid |
| `monitor()` | none | `source, as_of, note, positions[] {id, destination, week_start, instrument, units, booked_to_date, expected_to_date {p10,p50,p90}, status ("behind" / "on_track" / "ahead"), release_by, days_to_release, release_decision_due}, counts, release_decisions_due`. `note` is null, or says why every position reads behind when no booking in the data is for a planned week (the public hotel data ends at arrivals on 31 Aug 2017) |
| `ingest(path, kind, dataset_id=None)` | CSV or Parquet path; `kind` is a canonical table name | `source, accepted, dataset_id, kind, file, rows, verdict, reasons[], errors[], row_errors[] {row, column, check, value}, missing_optional[], coverage`. Rejects files over 50 MB, other file types and unknown columns; nothing in a file is executed |
| `datasets()` | none | list of `{source, dataset_id, tables {kind: {file, rows, coverage}}, active}` |
| `rebuild(dataset_id)` | id from `ingest` | `source: "uploaded", dataset_id, switched, as_of, verdict, reasons[], lots, positions, seconds`; afterwards every method above answers from the uploaded data |

Demo for the Data hub: `uv run python scripts/demo_upload.py` writes the Resort Hotel's bookings to `data/processed/demo/resort_bookings.csv` and ASSUMED contract terms to `data/processed/demo/resort_supplier_terms_inr.csv`, both in rupees at an assumed ₹100 per euro (the API rejects other currencies). Upload both with the same dataset id (kinds `bookings` and `supplier_terms`) and rebuild: verdict `ready`, 62 positions on 130 lots. The terms are the synthetic world's cost shares times each room type's median rate, not real supplier terms. Uploaded lot ids are `<product_key with : as ->-<week>` (for example `PT-RESORT-A-2017-12-04`).

Synthetic contract terms are assumptions: `ml/reports/synthetic_assumptions.md`. Elasticity
(used by `pricing`) has only been validated on synthetic data.

### Timings (measured on the build laptop, idle, 8 Dec 2026)

| Call | Time |
|---|---|
| First call after start (builds the planning inputs; `warm_up` does this) | 9.9 s |
| `allocate` at 30m and 91m INR budgets (warm) | 2.6 s each, solved to optimality |
| `allocate` at the default 61m INR budget (warm) | 10.4 s: the 8 s solver limit is reached and the best plan found is returned with `solver.cut_short: true` (gap 2.5%) |
| `negotiation` (cold, includes the first build) | 10.1 s |
| `monitor` | 0.3 s first call, 0.1 s after (booking curves and per-product nights cached per data set and as-of date) |
| `stress`, `term_value`, `evaluate_offer`, `pricing`, `position` (warm) | under 0.3 s each |
| `evaluate_offers` (12 offers, warm) | 0.07 s |
| `release_advice` (warm) | 0.06 s |
| `direct_contract_candidates` (warm) | 0.05 s |
| `sensitivity` (portfolio, 6 changes, warm) | 0.5 s |
| `track_record` | under 0.01 s (reads a report) |
| `explain` | 12 s first call (fits the p50 model), under 0.1 s after |
| `risk_events` (warm) | 0.05 s |
| `fare_outlook` | 18 s first call (fits the fares model on 1.6 m rows), 0.02 s after |
| `replan` | under 0.01 s (reads a report) |
| `pledges` | under 0.01 s (reads a report) |

The HiGHS interface used (`scipy.optimize.milp`) has no warm start; speed comes from caching the
planning inputs and solving only over candidates that add expected profit. Pass a larger
`time_limit` to `allocate` for a tighter plan; a cut-short solve is never silent.
