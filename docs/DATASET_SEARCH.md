# Public dataset search, 5 Dec 2026

Checked against repository records. Airfare time machine, FreshRetailNet-50K and Inside Airbnb (Bangkok, Singapore, Istanbul) were downloaded the same day; the Zenodo sets are restricted and were not.

## Worth adding

| Dataset | Content | Access and licence | Use | Limit |
|---|---|---|---|---|
| [Portugal hotel bookings 2023 to Sep 2026](https://zenodo.org/records/24760377), N. Antonio | Over 1,000 properties, 1.4 GB | CC BY 4.0 stated, files restricted: request needed | Recent, multi-property hotel demand and cancellations | Columns not visible before access |
| [Hotel bookings 2014-2023](https://zenodo.org/records/18119072), N. Antonio | 4 hotels, 670,343 bookings | Restricted, NDA and authorisation | Long history | NDA may not suit a hackathon submission |
| [Airfare time machine](https://www.kaggle.com/datasets/pooyanayebi/airfare-time-machine-us-flight-prices) | 38.6M fare observations, 50 US routes, searched daily 12 Mar to 30 Sep 2026, 7-180 days ahead, 233 MB | "Research and educational use"; scraped from Google Flights | Fare movement and buy-or-wait | US only, no seats, not for commercial use |
| [FreshRetailNet-50K](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K) | 50,000 store-product series, 90 days, hourly stock-out status | CC BY 4.0 | Test sold-out correction on real stock-outs | Fresh retail, not travel |
| [Inside Airbnb](https://insideairbnb.com/get-the-data/) | Calendar availability and listings; includes Bangkok, Singapore, Istanbul, European cities | CC BY 4.0, attribution; do not republish per community guidelines | Destination supply tightness signal | Rentals, not hotels; unavailable can mean booked or blocked; India and Dubai not seen in the list parsed |

## Unresolved

| Dataset | Issue |
|---|---|
| Trivago RecSys 2019 (search sessions) | Official page did not resolve; Kaggle copies show licence "Unknown" |
| Expedia 2013 search logs | Rules text could not be read; needs a manual check while logged in |
| Dubai DET tourism reports | PDF-style reports; no download feed found |

## Rejected

| Dataset | Reason |
|---|---|
| "Air India revenue management" (Kaggle) | Its own description says it is simulated |
| Fictional hotel and synthetic Bangalore hotel sets | Not real data |

## Still not found

Hotel searches joined to sold-outs, supplier cost, minimum commitment and release terms. These stay simulated unless TBO provides them.

## Access request draft (Zenodo record 24760377)

> We are a two-person student team building a prototype for a travel inventory forecasting hackathon. We request access to "Hotel bookings from Jan. 1, 2023 to Sep. 30, 2026" to train and evaluate demand and cancellation models. We will cite the dataset, will not redistribute it, and will not attempt to identify any property or person.
