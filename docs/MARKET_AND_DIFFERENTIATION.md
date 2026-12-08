# Market, fit and differentiation

Source IDs refer to `SOURCES.md`.

## 1. What exists

From a limited public search on 5 Dec 2026. Vendor pages only, so a missing feature means "not described on the page we read", not "does not exist".

| Product | What its page describes | Not described there |
|---|---|---|
| [SkyAllot](https://www.skytool.it/en/skyallot/) | Flight allotment upload, pricing calendars, sharing among consolidators | Demand forecast, how much to buy, budget, release process |
| [eazyPNR](https://www.eazypnr.com/for-buyers.html) | India series-fare marketplace where agencies buy and sell series fares (K1); live seat counts, cut-off dates | Demand forecast, purchase quantity, budget, pricing guidance for sellers |
| [AIR iQ](https://airiq.in/) | B2B booking platform for agents: live airline and hotel inventory, ticketing, booking management, API (K2) | Agents buying or selling series fares from each other, release dates, forecast, purchase quantity, budget |
| [Travel Studio](https://www.opendestinations.com/travel-studio-software-for-tour-operators/) | Tour operator reservations, contracting, allocations, yield management (named only) | Release, forecast, purchase quantity, budget |
| [Juniper, buyers page](https://ejuniper.com/en/buyers/) (partly read) | Distribution network and booking products | Allotment, forecast, purchase quantity, budget |
| [Top Dog](https://www.topdogtravelsystems.com/) | Tour operator reservations, own contracts and supplier stock | All of the above |

Defensible statement: *among the products we reviewed, none describes deciding how much inventory to buy within a budget.* We do not claim that no such product exists. Large bedbanks may have internal tools.

## 2. What TBO's own words point to

| TBO fact | Our inference | Product response |
|---|---|---|
| Business does not require maintaining inventories (T3), hotels negative working capital (T4) | Committed buying is a sensitive change | Capital is released in stages, on evidence |
| Advances to suppliers exist (T2) | Some money already goes out early; we do not know on what terms | Ask. Model existing advances as positions if relevant |
| Conflict, airport attacks, riots, cancellations (T7-T9); outlook not predictable (T12) | Forecasting shocks is not credible; limiting exposure is | Disruption desk |
| MCP experiments (T10) | Tool access from assistants is of interest | Ship an MCP server beside the REST API |
| Contracts with chains and luxury hotels (T13) | Supply teams negotiate; automated long-tail negotiation is not wanted | Negotiation brief for humans |
| About 40% direct in core (T5) | Direct supply is a lever | Direct-contract candidate list |
| Public API specs expose booking history, cancellation deadlines, price re-check (T16, T17) | A read-first integration is plausible | Adapters shaped on those methods |

## 3. Differentiators

These are our design ideas. We have not seen what other teams will build, so none is claimed as unique.

| # | Feature | What it does | Why an engineering leader would care |
|---|---|---|---|
| 1 | **Incremental profit over free sale** | Values a buy only by what it adds beyond what TBO would earn selling the same hotel without committing (better rate, availability after free sale closes) | Counting all margin on pre-bought rooms overstates value. This is the correct objective |
| 2 | **Capital autonomy ladder** | Shadow (no money), then approve-every-buy, then capped auto-approval. Promotion needs measured gates; breach demotes | Safe path into production |
| 3 | **Decision ledger** | Each recommendation stores data snapshot, model and solver versions, constraints, approver; can be re-run identically and scored later | Audit, debugging, trust |
| 4 | **Disruption desk** | Mark an event on a city or corridor: exposed capital, deadlines, recommended releases, stress-tested allocation | Directly relevant to T7-T9 |
| 5 | **Price of a contract term** | Re-solves to show what a later release date, smaller minimum or higher refund is worth in rupees | Turns the optimiser into negotiation leverage |
| 6 | **Negotiation brief** | Per hotel: walk-away rate, maximum rooms, release date required | Usable by supply teams as is |
| 7 | **Agent demand pledges** | Before committing, agencies can register soft interest in an early allocation; measured pledge-to-booking rate feeds the forecast | De-risks buys using TBO's two-sided network |
| 8 | **Abstain** | "Cannot recommend" with the missing data named | Prevents confident wrong answers |
| 9 | **Season replay** | Week-by-week simulation against other policies on identical events | Proof rather than claims |
| 10 | **MCP and REST** | Read tools open to assistants; write actions need human approval | Fits T10 with control |

Build order: 1, 3, 9, 4, 5, 6, 2, 8, 10, 7.

## 4. Integration

| Level | TBO provides | Changes on TBO side |
|---|---|---|
| 0 File | Export of bookings, cancellations, searches, supplier terms | None to systems |
| 1 Read adapter | Credentials or a replica feed | Access only |
| 2 Events | Booking, cancellation, availability events | Publish events |
| 3 Action | Approved plan creates draft commitments | A receiving endpoint or workflow |

- Public specs (T16, T17) are buyer-facing. Search logs, sold-outs and look-to-book almost certainly need internal data; confirm with TBO.
- We have no TBO credentials. The prototype uses a mock shaped on the public specs and says so.
- "Minimal change" is a design goal until TBO engineering confirms it.

## 5. Engineering targets

Targets we set, to be measured and published, pass or fail.

| Area | Target |
|---|---|
| Forecast | Beats pickup and seasonal naive on pinball loss in rolling backtests; P10-P90 coverage within 5 points of 80% |
| Budget and constraints | Zero violations across all test runs |
| Optimiser | 5,000 lots, 500 scenarios: under 60 s on a laptop, optimality gap reported |
| API | Read p95 under 300 ms at 50 concurrent users |
| Reproducibility | Same snapshot and seed give the same plan |
| Tests | Core logic coverage 85% or more; leakage tests in CI |
| Security | Role-based access, secrets outside code, input validation, audit log |
| Failure | Model or solver failure falls back to last approved plan and flags it |

"Highly accurate" will be stated only as measured results on named datasets.
