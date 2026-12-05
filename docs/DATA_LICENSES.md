# Data licence log

Checksums and exact URLs: `data/manifest.lock.json`. Raw data is not committed.

| Key | Dataset | Declared licence | Checked | Caveat |
|---|---|---|---|---|
| hotel_bookings | Hotel booking demand (Antonio et al.), Kaggle cleaned mirror | CC BY 4.0 | Kaggle record, 5 Dec 2026 | Row counts per hotel match the paper |
| india_fares | EaseMyTrip fare snapshots | CC0 | Kaggle record, 5 Dec 2026 | Scraped by the uploader |
| dgca_domestic_city, dgca_international_city | DGCA city-pair traffic, parsed by Vonter, pinned commit | ODbL 1.0 | Repository, 5 Dec 2026 | Attribute DGCA and the repository; third-party parsing |
| us_fares_2026 | Airfare time machine, US, 38,584,829 fares | "Research and educational use" | Kaggle record, 5 Dec 2026 | Scraped from Google Flights; not for commercial use |
| freshretail_train, freshretail_eval | FreshRetailNet-50K, pinned revision | CC BY 4.0 | Dataset card, 5 Dec 2026 | Grocery retail, used only to test sold-out correction |
| airbnb_bangkok, airbnb_singapore, airbnb_istanbul | Inside Airbnb, snapshots of Sep 2026 | CC BY 4.0 | Data policy page, 5 Dec 2026 | Attribute; do not republish raw files |
| weather_lisbon, weather_faro | Open-Meteo historical weather API, daily, Jun 2015 to Sep 2017 | CC BY 4.0 (API data) | Licence and terms pages, 5 Dec 2026 | Free API is for non-commercial use only; credit "Weather data by Open-Meteo.com" with a link wherever shown. Sites are assumed hotel locations (SOURCES D8, unverified). Exploration only |
| ecb_fx | ECB euro foreign exchange reference rates, full history | Free reuse with the ECB cited as source | ECB disclaimer page, 5 Dec 2026 (read via a summarised fetch; check the wording by hand) | State any modification (we derive INR cross rates) |
| (library) | python-holidays | MIT (package metadata) | Installed package, 5 Dec 2026 | Calendar data; announcement dates are our assumption |
| expedia_flights | Expedia flight prices, full: 82,138,753 itineraries, 235 routes, searches 16 Apr to 5 Oct 2022 (5.9 GB zip, stored as 4.4 GB Parquet) | CC BY 4.0 (declared) | Kaggle record | Collected from Expedia by the uploader. `seatsRemaining` is as displayed (0 to 10). Models use a fixed 10% hash sample of non-stop itineraries |

## Observations at first load (5 Dec 2026)

- Hotel: 119,390 rows; 180 with no guests, 715 with no nights, 2 with implausible rates. Flagged, not dropped.
- Hotel: `Non Refund` bookings show 99.4% cancellation and `PRT` guests 56.6%. Both fields are held out until an ablation clears them.
- DGCA domestic routes: Apr 2015 to Oct 2026, 137 distinct months, so some months are missing. Handle as gaps, not zeros.
- US fares: 50 routes, searches 12 Mar to 30 Sep 2026, 7 to 180 days before departure. No seat counts.
- FreshRetailNet: 44% of training series-days have at least one stock-out hour between 6:00 and 22:00.
- Airbnb calendars look forward one year from a single snapshot and carry no price (prices are in listings). They show availability at one moment, not bookings, and unavailable may mean blocked by the host.

## Observations from `ml/eda.py` (5 Dec 2026)

Full output: `ml/reports/eda.json`. Points that change how data is used:

- Hotel: monthly median rate and rooms sold are strongly correlated (City 0.78, Resort 0.63), so price effects cannot be read from a plain regression on this data.
- Hotel: in this dataset `is_canceled` is also 1 for no-shows (1,207 rows). The canonical mapping uses `reservation_status` to separate them, and no-shows count as sold rooms.
- Every one of the 2,000 FreshRetailNet series sampled has at least one stock-out day, so sold-out tests cap individual fully observed days, not whole series.
- US fares are not mapped to `inventory_snapshots`: they have no seat counts.
