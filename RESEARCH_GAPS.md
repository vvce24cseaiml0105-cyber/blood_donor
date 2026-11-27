# Research gaps addressed by this project

**Project:** Privacy-Preserving Online Blood Donor Finder Using Federated Learning on Cloud (Mysuru district prototype)

## Reference system reviewed

**e-RaktKosh** is the Government of India's national blood-bank portal (Ministry of Health and Family Welfare). We reviewed its public pages on **22 November 2026**: Blood Availability Search and Blood Center Directory for Mysuru.

e-RaktKosh is authoritative and covers the whole country. This project does not replace it. It is a **district-scale prototype** that explores improvements a portal like it could adopt.

### What we observed (22 Nov 2026)

| Observation | Evidence |
|---|---|
| Availability search needs state, district, centre, group and component chosen; our component search (Packed Red Blood Cells) showed **"No data"** | Screenshot of the Blood Availability page |
| Some directory entries have **no phone or email** ("–"), for example two Blood Storage Units in Mysuru | Screenshot of the Blood Center Directory, Mysore district |
| Stock figures depend on each blood centre updating them. Users report updates as **infrequent (about daily)**. A "Last Updated" column exists, but nothing shows how fresh the figure is. | Availability table columns; user report |
| No public link between a donation and where the blood went | Not offered on the public pages |
| No demand forecasting or shortage warning | Not offered on the public pages |

## Gaps and how this project addresses them

| # | Research gap | How this project addresses it | Where |
|---|---|---|---|
| 1 | **Stale or unknown stock data** | Hospitals confirm or update stock themselves. Every result shows a **freshness badge**: confirmed within 24 h, older, or never confirmed. Pages refresh every 5 seconds. | `/availability`, `/live`, `routes/hospital.py` |
| 2 | **Component-level availability with correct expiry** | 5 components, each with its own shelf life: whole blood 35 d, packed red cells 42 d, platelets 5 d, plasma and cryo 1 year. Expired units stop counting automatically. | `stock.py` (`COMPONENTS`) |
| 3 | **Compatibility guidance** | Optional "include compatible groups" for **stock** as well as donors. Red cells, plasma (reverse ABO) and platelets (ABO-identical) follow different rules. | `stock.compatible_groups` |
| 4 | **Nearest centre without tracking the user** | "Sort by distance from me" is calculated **in the browser**; the location is never sent to the server. | `static/js/nearby.js` |
| 5 | **Incomplete contact data** | Blood-centre contacts from the public directory are shown, with a clear "not listed" when missing, plus one-click Directions and Request. | `karnataka.py`, `/availability` |
| 6 | **Wastage from expiry** | Units expiring within 3 days are flagged, with **transfer suggestions** to open requests at other hospitals. Issuing always uses nearest-expiry units first. | `stock.expiry_alerts`, Admin → Blood stock |
| 7 | **Traceability (vein-to-vein)** | Each unit has a code. Anyone can **trace** it from collection, through hospital verification, to the request it was issued to. Donor and patient stay pseudonymous. | `/trace` |
| 8 | **Request-to-fulfilment tracking** | Requests record units needed. Units received are counted from verified donations plus stock issued, and the request is **auto-fulfilled** when complete. | `v_request_units`, `donation_review.py` |
| 9 | **Trust and tamper-evidence** | Append-only activity log with a **SHA-256 hash chain**, verified on every page load. Separate login history for every role. | `audit.py`, `/live` |
| 10 | **Demand forecasting without sharing patient data** | **Federated learning (FedAvg)** across hospitals with **secure aggregation**: the server sees only the sum of masked updates. Optional differential privacy. | `federated/`, `/forecast` |
| 11 | **Donor privacy** | Contacts shown only with consent and only to logged-in users. Pseudonymous donor IDs in public. Passwords hashed; CSRF protection. | `routes/main.py`, `auth_utils.py` |
| 12 | **Exportable records for audit** | One-click Excel export (13 sheets) plus SQL views for MySQL Workbench. | `export_xlsx.py`, `database/reports.sql` |

## Honest limitations

- **Demo data:** the hospital stock is entered for the demo. Real deployment needs agreements with each blood centre, which would update stock through hospital logins or an API.
- **Approximate locations:** map pins and distances are approximate. Directions use Google Maps for exact addresses.
- **Compatibility is general guidance:** cross-matching by the blood bank is always required.
- **Simulated federated learning:** the FL hospitals use simulated data (see `FEDERATED_LEARNING.md`).
- **Scope:** Mysuru district only, by design for the prototype.

## One-line summary for the viva

> "Existing portals such as e-RaktKosh show stock that blood centres update periodically, with no indication of freshness, wastage or where blood went. Our prototype adds hospital-confirmed stock with freshness badges, component-level expiry, compatibility-aware search, privacy-preserving near-me sorting, expiry-transfer suggestions, unit traceability, a tamper-evident log, and federated, securely aggregated demand forecasting, all for Mysuru district."
