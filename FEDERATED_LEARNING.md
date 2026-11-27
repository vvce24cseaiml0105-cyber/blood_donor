# Federated Learning in the Online Blood Donor Finder

**Project title:** Privacy-Preserving Online Blood Donor Finder Using Federated Learning on Cloud

The project has three parts:

| Part | What it does | Where |
|---|---|---|
| Web application | Register donors, search by blood group and city, emergency requests, Mysuru hospital map | `app.py`, `routes/`, `templates/` |
| Federated learning | Hospitals train one shared AI model **without sharing their data** | `federated/` |
| Cloud | The Flask server coordinates training and serves predictions (deployable to AWS EC2 + RDS) | `routes/forecast.py`, `deployment/` |

---

## 1. The problem

Three hospitals in Mysuru each keep their own records: weekly blood requests and donors available per blood group. Together, those records could train an AI model that predicts **next week's blood demand** and warns about **shortages**.

The usual approach is to copy every hospital's data into one central database. Hospitals can't do that freely, because the data is sensitive and protected.

**Federated learning** solves this: *the model travels to the data, the data never travels.*

## 2. How it works in this project

```
  Hospital A               Hospital B               Hospital C
  (private CSV)            (private CSV)            (private CSV)
       |                        |                        |
  train locally            train locally            train locally
       |                        |                        |
       +------ weights only ----+------ weights only ----+
                                |
                                v
                  CLOUD SERVER (Flask app)
              FedAvg: global = Σ (n_k / n) · w_k
                                |
           improved global model sent back, repeat 30 rounds
                                |
                                v
          Blood Donor Finder: shortage forecast + search alerts
```

| Step | What happens | Code |
|---|---|---|
| 1. Private data | Each hospital's history is in its own folder, `federated/hospitals/<id>/demand_history.csv` | `federated/data.py` |
| 2. Server sends model | The server starts with a global model (15 numbers) and sends it to every hospital | `server.py` → `run_federated_training()` |
| 3. Local training | Each hospital runs 5 gradient-descent passes on its own data | `client.py` → `HospitalClient.fit()` |
| 4. Send updates | A hospital returns **only** `(weights, number_of_rows)` | `HospitalClient.fit()` |
| 5. Aggregate | The server combines the weights with **Federated Averaging**, weighted by data size | `server.py` → `fedavg()` |
| 6. Repeat | The new global model goes back out, for 30 rounds | `run_federated_training()` |
| 7. Use the model | Each hospital predicts next week locally and shares only its total per blood group. The website compares those totals with live available donors | `client.forecast()`, `routes/forecast.py` |

### The model

```
predicted units next week = (average of last 4 weeks) × (1 + weights · features)
```

Inputs (the same for every hospital):
- blood group (8 yes/no flags)
- time of year (sine and cosine of the week number)
- dengue season (July–October)
- last week compared with the 4-week average
- donors available compared with demand

The model is trained as linear regression with gradient descent. It is deliberately simple, so every step of federated learning is visible and the weights are easy to average. A bigger model, such as a neural network, would use exactly the same federated loop.

### What leaves a hospital

| Shared with the server | Never shared |
|---|---|
| Model weights (15 numbers), **masked**: only their sum is readable | Patient or donor records |
| Number of training rows (inside the masked vector) | Weekly demand history |
| One validation-error number | Donor lists and contact details |
| Forecast totals per blood group, **masked** | |

`tests/test_federated.py` checks that a hospital's update contains only weights and a count, and that the saved model file contains no raw history.

### Secure aggregation: the server sees only the sum

Federated learning alone still lets the server see each hospital's weights, and weights can leak information about the data. So the project also adds **secure aggregation**, in `federated/secure_agg.py`. It is a simplified version of Google's pairwise-masking protocol (Bonawitz et al., 2017):

1. Each hospital creates an **X25519** key pair and publishes only its public key. The server passes public keys around but can't work out any secret.
2. Every pair of hospitals computes the same shared secret (Diffie–Hellman) and expands it with **HKDF-SHA256** into a random mask. The masks are new every round.
3. In each pair, one hospital **adds** the mask to its update and the other **subtracts** it.
4. The server adds up all the masked updates. Every mask appears once with + and once with −, so they cancel **exactly** and only the true sum remains. The values are 64-bit fixed-point integers, so nothing is lost to rounding.

Example from the last training run (shown on `/forecast` for demonstration):

| Hospital A, last round | Value 1 | Value 2 | Value 3 |
|---|---|---|---|
| Real update (stays in the hospital) | 9.21 | −56.81 | 77.99 |
| What the server received | −469,159,686,068 | 194,241,894,834 | 424,609,151,403 |

Each training run creates new keys, so your numbers will differ.

The trained model is **identical** with or without secure aggregation: error 3.10 and the same forecast. Privacy improves at no cost in accuracy. It is on by default; `--no-secure-agg` turns it off for comparison. Four tests check it:
- the masks cancel exactly
- a single masked update looks like noise
- the masks change every round
- without every hospital's part, the sum can't be read

## 3. Results

Run with `flask --app app fl-train`. Error is the mean absolute error in **units of blood per week**, measured on the last 12 weeks each hospital held back for testing.

| Hospital | History | Trained alone | Federated | Improvement |
|---|---|---|---|---|
| Hospital A, government trauma centre | 2 years | 3.54 | 3.49 | 1% |
| Hospital B, multi-speciality | 2 years | 3.15 | 2.92 | 7% |
| Hospital C, cancer & cardiac (new) | 30 weeks | 4.68 | 2.89 | **38%** |

- **Pooling all data in one place** (what federated learning avoids): 3.10
- **Federated:** 3.10, the same accuracy without collecting any data

Takeaway: the hospital with the least data gains the most. Hospital C has records for only one dengue season, and it learns the seasonal surge from Hospitals A and B.

### Privacy vs accuracy (differential privacy)

Each hospital can clip its update and add random noise before sending it (`--dp-noise`), so no single record can be worked out from the update.

| Noise | Error (units/week) |
|---|---|
| 0 (off) | 3.10 |
| 0.02 | 3.25 |
| 0.05 | 3.59 |
| 0.10 | 4.40 |

More noise gives more privacy but less accuracy.

## 4. How it connects to the website

- **AI Forecast page (`/forecast`)** shows, for each blood group: predicted demand in Mysuru next week, the trend against the last 4 weeks, available registered donors (live from MySQL), and the shortage risk.
  - **High:** donors cover less than 25% of predicted demand
  - **Medium:** donors cover less than 75%
  - **Low:** donors cover 75% or more
  
  The page also shows the architecture, the error chart per round, and the before/after table.
- **Donor search:** searching for a blood group with Medium or High risk shows an alert above the results, for example *"AI forecast: high shortage risk for O- in Mysuru"*.
- **Retraining:** admins can press **Retrain now** on `/forecast`, or run the CLI command.

The two features are separate and work together. **Federated learning predicts shortages**, and **the donor database finds the actual donors.**

## 5. Run it

```bash
pip install -r requirements.txt
flask --app app fl-train                    # 30 rounds, prints every round
flask --app app fl-train --dp-noise 0.05    # with differential privacy
flask --app app fl-train --no-secure-agg    # without secure aggregation (to compare)
flask --app app fl-train --rounds 50        # more rounds
python -m pytest tests/test_federated.py -v
```

Then open http://127.0.0.1:5000/forecast/.

## 6. Honest limitations (say these in the viva)

1. **Simulated hospitals.** Real hospital data isn't available to students, so `federated/data.py` generates realistic weekly data for three hospitals with different patterns. The hospital names are generic on purpose, so real hospitals aren't linked to made-up numbers.
2. **All in one process.** The three clients run inside the same Python program. In a real deployment each `HospitalClient` would run on the hospital's own server and talk to the cloud over HTTPS. The **Flower** framework (`flwr`) provides that networking; `HospitalClient` already has Flower's `fit` / `evaluate` structure, so moving to Flower is mostly wrapping code.
3. **Still not complete security.** Secure aggregation (on by default) hides each hospital's update from the server, and differential privacy (optional) limits what the combined model reveals. Still missing:
   - **Dropout recovery:** if one hospital disconnects mid-round, the sum can't be read. The full protocol secret-shares keys to recover.
   - **Key authentication:** certificates that prove each public key really belongs to that hospital.
   - **Poisoning defences:** robust aggregation, so a dishonest hospital can't spoil the model.
   - **Encrypted transport:** TLS between hospital servers and the cloud.
   - **Approvals:** legal agreements and ethics approval, for example under India's DPDP Act 2023.
4. **Risk assumes one unit per donor** and counts only donors registered on this site. Real blood-bank stock isn't included.

## 7. Explaining it to your guide (about 1 minute)

> "Our project is an Online Blood Donor Finder with federated learning. Hospitals keep their blood-demand records in their own databases. Instead of collecting that data centrally, our cloud server sends a shared model to each hospital. Each hospital trains it locally and sends back only the model weights, hidden by secure aggregation so the server can read only their sum. The server combines them with Federated Averaging and repeats this for 30 rounds. The final model reaches the same accuracy as pooling all the data (3.10 units per week). The newest hospital, which has the least history, improves its accuracy by 38%. The website uses this forecast together with the live donor database to show shortage alerts, for example rising O-negative demand in Mysuru, and then helps users find matching donors."

## 8. Likely viva questions

| Question | Short answer |
|---|---|
| Why not just collect all the data? | Privacy and law: medical data can't be freely shared. Federated learning gets the same accuracy without moving it. |
| What is FedAvg? | A weighted average of the hospitals' weights. A hospital with more data counts more: `Σ (n_k/n)·w_k`. |
| What is non-IID data? | Each hospital's data looks different (trauma vs cancer centre, 2 years vs 30 weeks). FedAvg still works, and this project shows it. |
| How do you know it works? | Error falls every round (chart), matches the pooled model, and beats training alone. 17 automated tests check the federated learning and secure aggregation. |
| Can the server see a hospital's weights? | No. With secure aggregation each update is hidden under pairwise random masks (X25519 + HKDF). The masks cancel only when all updates are added, so the server learns just the sum, and the model is identical. |
| What if a hospital drops out mid-round? | Then the masks don't cancel and that round can't be read. The full protocol fixes this by secret-sharing keys; that is future work here. |
| Is it fully private? | No. Secure aggregation hides individual updates, and differential privacy limits what the final model reveals. Dropout recovery, key certificates, poisoning defences, TLS and legal approval are still needed for a real deployment. |
| Why not Flower? | The algorithm is written out in about 150 lines of numpy so every step can be explained. Flower would add real networking between hospital servers. |
