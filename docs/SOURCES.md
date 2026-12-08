# Source register

Rule: no factual claim goes into the product, deck or video without a row here. Our own ideas, inferences and targets are labelled as such.

**Grades.** A: primary (company filing, official transcript, original paper, dataset host record) and checked in the document. B: author or maintainer claims, or third-party processing of primary data. C: vendor, glossary, blog or secondary page. C is never used on a slide as fact.

Checked 5 Dec 2026. Page numbers are PDF page numbers.

## TBO

| ID | Claim | Source | Grade |
|---|---|---|---|
| T1 | "Under this model, we receive inventory from Suppliers and apply a mark-up before offering it to our Agents" (B2B rate model) | [Annual Report 2024-25](https://nsearchives.nseindia.com/annual_reports/AR_26907_TBOTEK_2024_2025_A_14072025175943.pdf) p21 | A |
| T2 | Other assets mostly comprise advances to suppliers: INR 2,339.53 million at 31 Mar 2025 (2,404.38 million a year earlier). The nature of the advances is not stated in that passage | Annual Report p100 | A |
| T3 | Audit order report: "The Company's business does not require maintenance of inventories" | Annual Report p142 | A |
| T4 | Hotels are a negative working capital business; air is "almost a working capital neutral"; "we do not fund the airline business" | [Q3 FY26 call, 11 Feb 2026](https://tbo-static-files.s3.eu-west-1.amazonaws.com/tbo-investor-relations/Financial-Reporting/Quarterly-Results/2025-26/Earning-Conference-Call-Data/Q3/Transcipt-Q3.pdf) p18 | A |
| T5 | TBO core is about 40% direct sourced ("in this quarter") | Q3 FY26 call p13 | A |
| T6 | Fiscal Q3 is "traditionally our weakest quarter", Q4 second best (organic business) | Q3 FY26 call p6 | A |
| T7 | Middle East is the most impacted market; it grew 10% in constant currency | [Q2 FY27 call, 3 Nov 2026](https://nsearchives.nseindia.com/corporate/9810411243_05112026150929_SETranscript.pdf) p4 | A |
| T8 | October 2026: management cites attacks on Saudi airports and cancelled prior bookings | Q2 FY27 call p5 | A (management statement) |
| T9 | Rioting in European cities: "increased cancellations as well as some reduction in demand" | Q2 FY27 call p6 | A (management statement) |
| T10 | TBO launched MCP integrations for AI assistants "in a very experimental manner" | Q2 FY27 call p11 | A |
| T11 | Virtual-card advance payments partly replaced by credit lines, releasing cash | Q2 FY27 call p21 | A |
| T12 | On Middle East outlook: "we have given up on predicting what is going to happen" | [Q1 FY27 call, 30 Jul 2026](https://nsearchives.nseindia.com/corporate/9810411243_05082026173620_SETranscript.pdf) p7 | A |
| T13 | AI-led long-tail contracting is not a focus; many contracts are with chains or large luxury hotels | Q1 FY27 call p26 | A |
| T14 | Q4 FY26: GTV INR 10,079 Cr, 32,751 monthly transacting buyers | [Investor presentation, 28 Jun 2026](https://nsearchives.nseindia.com/corporate/9810411243_28062026232325_SEInvestorPres28062026.pdf) slide 13 | A |
| T15 | Chief Supply Officer: Peter Palli | Same, slide 15 | A |
| T16 | Hotel API v7.0 (document dated Feb 2018) includes `HotelSearch`, `HotelCancellationPolicies`, `AvailabilityAndPricing` (with `PriceChanged`), `HotelBook`, `HotelBookingDetailBasedOnDate`, `HotelCancel`; policies carry `LastCancellationDeadline` | [TBOHolidays spec](https://api.tbotechnology.in/pdf/TBOHolidays_HotelAPI_v7.pdf) | A, may not be the current version |
| T17 | Air API lists Search, FareRule, FareQuote, Book, Ticket, GetBookingDetails, ReleasePNR, GetLastTicketDate | [TBO Air API help](https://searchapi.tboair.com/Help) | A, may not be the current version |

## Data

| ID | Claim | Source | Grade |
|---|---|---|---|
| D1 | Hotel booking demand: 40,060 + 79,330 bookings, two Portuguese hotels, arrivals Jul 2015 to Aug 2017, open access CC BY article | [Antonio et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC6297060/) | A |
| D2 | Its variables are valued as of the day before arrival (to limit leakage for their purpose) | Same | A |
| D3 | Kaggle mirror of D1 declares CC BY 4.0 (cleaned copy) | [Kaggle record](https://www.kaggle.com/datasets/jessemostipak/hotel-booking-demand) | A for the declared licence |
| D4 | Expedia one-way fares, searches 16 Apr to 5 Oct 2022, 16 US airports, `seatsRemaining`, 31.09 GB, declared CC BY 4.0 | [Kaggle record](https://www.kaggle.com/datasets/dilwong/flightprices) | A for the record; uploader-collected from Expedia |
| D5 | EaseMyTrip fares, declared CC0; collected by web scraping | [Kaggle record](https://www.kaggle.com/datasets/shubhambathwal/flight-price-prediction) | A for the record; same caveat |
| D6 | India city-pair traffic parsed from DGCA reports, mid-2015 onward, ODbL 1.0 | [vonter/india-aviation-traffic](https://github.com/vonter/india-aviation-traffic) | B |
| D8 | Hotel H1 (resort) is in the Algarve and H2 (city) in Lisbon | D1 article; automated fetch blocked by a CAPTCHA | **Unverified. Used only to choose weather sites for exploration** |
| D9 | Open-Meteo API data are CC BY 4.0; the free API may be used only for non-commercial purposes; credit with a link is required | [Licence](https://open-meteo.com/en/licence), [terms](https://open-meteo.com/en/terms) | A |
| D10 | ECB website information may be used freely if reproduced accurately with the ECB cited as source; modifications must be stated | [ECB disclaimer](https://www.ecb.europa.eu/home/disclaimer/html/index.en.html) | B (read through a summarised fetch; confirm wording) |
| D11 | ECB reference rates are quoted against the euro and include USD and INR | [ECB reference rates](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html); downloaded file header | A (file header checked) |
| D7 | BTS T-100 route seats and passengers | Official page refused our request | **Unverified. Not used until checked by hand** |

## Methods

| ID | Claim | Source | Grade |
|---|---|---|---|
| M1 | In M5 (retail sales), most methods examined used LightGBM; the winner was an equal-weighted combination of LightGBM models. Third place used neural networks. All top 50 used cross-learning | [Makridakis et al., preprint](https://statmodeling.stat.columbia.edu/wp-content/uploads/2021/10/M5_accuracy_competition.pdf) pp. 20-24 | A (preprint of the journal paper) |
| M2 | Chronos-2 authors (Amazon) report the highest GIFT-Eval win rate (79.8% on WQL); their pretraining data partly overlaps some training portions | [arXiv 2510.15821](https://arxiv.org/abs/2510.15821) | B |
| M3 | In controlled tests of simple covariate relationships, TabPFN-TS captured them better than Chronos-2 | [arXiv 2605.12200](https://arxiv.org/abs/2605.12200), workshop paper | B |
| M4 | Unconstraining methods overview | [Guo et al. 2012](https://onlinelibrary.wiley.com/doi/10.1155/2012/270910) | B, not yet read in full |
| M6 | Conformalized quantile regression: Romano, Patterson, Candès (2019) | [arXiv 1905.03222](https://arxiv.org/abs/1905.03222) | A for title, authors, year; venue not checked |
| M7 | Double/debiased machine learning: Chernozhukov, Chetverikov, Demirer, Duflo, Hansen, Newey, Robins (2016) | [arXiv 1608.00060](https://arxiv.org/abs/1608.00060) | A for title, authors, year |
| M8 | CVaR optimisation by linear programming: Rockafellar and Uryasev, "Optimization of conditional value-at-risk", Journal of Risk 2(3), 2000, pp. 21-41 | [DOI 10.21314/JOR.2000.038](https://doi.org/10.21314/JOR.2000.038) | A |
| M9 | `scipy.optimize.milp` "is a wrapper of the HiGHS linear optimization software" | [SciPy docs](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html) | A |
| M10 | Platt scaling (Platt 1999); Powell's censored least absolute deviations and Buchinsky's iterated linear programming for censored quantile regression | Named in code comments only | **Unverified: citations not checked; methods are implemented and tested in our code** |
| M5 | Allotment and release practice | [Glossary](https://www.reservationhub.net/glossary/allotment) | C. Confirm with TBO |

## Market

| ID | Claim | Source | Grade |
|---|---|---|---|
| K1 | eazyPNR: "A free marketplace where travel agencies buy and sell series fares"; "Live seat counts and sales reports"; buyers see seller, seats left, fare and cut-off. No pricing guidance for sellers found | [eazyPNR home](https://www.eazypnr.com/) and [for buyers](https://www.eazypnr.com/for-buyers.html), read 8 Dec 2026 | B (vendor page; its example screen is marked illustrative) |
| K2 | AIR iQ: a "B2B travel platform" that "helps travel agents sell more with live flight and hotel inventory, instant ticketing and one clear booking view"; no agent-to-agent series-fare marketplace described | [AIR iQ home](https://airiq.in/), read 8 Dec 2026 | B (vendor page) |

## Corrections made in this audit

| Earlier statement | Correct position |
|---|---|
| "Pre-buying spends cash TBO does not spend today" | Wrong as stated. TBO reports advances to suppliers (T2). What is supported: hotels are negative working capital (T4), so committing earlier would use cash. Whether TBO already commits to inventory is unknown |
| LightGBM "dominated M5's top entries" | See M1. Also, M5 is retail, so it only justifies testing LightGBM first |
| TBO picture based on Q3 FY26 call | Two newer calls exist (T7 to T13) |
| 64% GTV / 87% gross profit | Came from round 1 material, not re-verified. Removed |
| "No public dataset contains..." | We found none in our searches |
| BTS T-100 listed as a source | Unverified (D7) |
