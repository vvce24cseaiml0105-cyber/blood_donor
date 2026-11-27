"""Private data that lives INSIDE each hospital.

Real hospital data is not available for a student project, so this module
simulates two years of weekly blood-demand history for three hospitals in
Mysuru. Each hospital's history is written to its own folder
(federated/hospitals/<id>/demand_history.csv) and is only ever read by that
hospital's client (federated/client.py). The server never opens these files.

The three hospitals deliberately have DIFFERENT patterns (non-IID data), which
is the normal situation in federated learning:
  * Hospital A - large government trauma centre: high O+ use, big dengue-season spike.
  * Hospital B - multi-speciality hospital: unusually high B+ demand.
  * Hospital C - cancer & cardiac centre: steady demand, heavy O- / AB+ use, low O- supply.
                 It only started keeping digital records 30 weeks ago, so on its own
                 it has seen just one dengue season - federated learning lets it
                 benefit from the longer history of Hospitals A and B.
"""
import csv
import math
import os
from datetime import date, timedelta

import numpy as np

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")

# Approximate share of each blood group in India's population.
GROUP_SHARE = {"O+": .35, "B+": .30, "A+": .21, "AB+": .07, "O-": .025, "B-": .02, "A-": .015, "AB-": .01}

HOSPITALS = [
    {"id": "hospital_a", "name": "Hospital A", "city": "Mysuru", "kind": "Government trauma centre",
     "base": 120, "dengue_boost": 0.35, "seed": 11, "weeks": 104,
     "demand_mult": {"O+": 1.25}, "supply_ratio": {"O-": 0.7}},
    {"id": "hospital_b", "name": "Hospital B", "city": "Mysuru", "kind": "Multi-speciality hospital",
     "base": 80, "dengue_boost": 0.25, "seed": 22, "weeks": 104,
     "demand_mult": {"B+": 1.45}, "supply_ratio": {"B+": 0.8}},
    {"id": "hospital_c", "name": "Hospital C", "city": "Mysuru", "kind": "Cancer & cardiac centre",
     "base": 60, "dengue_boost": 0.30, "seed": 33, "weeks": 30,
     "demand_mult": {"O-": 2.2, "AB+": 1.5}, "supply_ratio": {"O-": 0.45}},
]

HOLDOUT_WEEKS = 12              # last 12 weeks kept back for local validation
# The model predicts a MULTIPLIER on the recent 4-week average demand, and its
# inputs are ratios too. That puts O+ (~120 units/week) and O- (~9 units/week)
# on the same scale, so one shared model fits every blood group - and no
# hospital has to share statistics to normalise its data.
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hospitals")


def is_dengue_season(d):
    """July-October: monsoon / dengue season, when platelet and blood demand rises."""
    return 7 <= d.month <= 10


def _week_starts(n_weeks, today=None):
    """The last `n_weeks` complete weeks (Monday dates), oldest first."""
    today = today or date.today()
    last_monday = today - timedelta(days=today.weekday()) - timedelta(weeks=1)
    return [last_monday - timedelta(weeks=n_weeks - 1 - i) for i in range(n_weeks)]


def generate_history(hospital, today=None):
    """Simulate weekly (units requested, donors available) per blood group."""
    rng = np.random.default_rng(hospital["seed"])
    rows = []
    for i, week in enumerate(_week_starts(hospital["weeks"], today)):
        season = 1 + 0.08 * math.sin(2 * math.pi * week.isocalendar()[1] / 52)
        if is_dengue_season(week):
            season += hospital["dengue_boost"]
        trend = 1 + 0.002 * i                       # slow growth in demand
        for g in BLOOD_GROUPS:
            mean = hospital["base"] * GROUP_SHARE[g] * hospital["demand_mult"].get(g, 1.0) * season * trend
            demand = int(rng.poisson(max(mean, 0.3)))
            supply = int(rng.poisson(max(mean * hospital["supply_ratio"].get(g, 1.1), 0.3)))
            rows.append({"week_start": week.isoformat(), "blood_group": g,
                         "units_requested": demand, "donors_available": supply})
    return rows


def hospital_dir(hospital_id):
    return os.path.join(DATA_DIR, hospital_id)


def ensure_local_data(hospital, today=None, overwrite=False):
    """Write the hospital's private CSV inside its own folder (if missing)."""
    folder = hospital_dir(hospital["id"])
    path = os.path.join(folder, "demand_history.csv")
    if overwrite or not os.path.exists(path):
        os.makedirs(folder, exist_ok=True)
        rows = generate_history(hospital, today)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return path


def load_local_history(hospital_id):
    """Read a hospital's history -> {blood_group: [(week_start, demand, donors), ...]} sorted by week."""
    path = os.path.join(hospital_dir(hospital_id), "demand_history.csv")
    series = {g: [] for g in BLOOD_GROUPS}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            series[r["blood_group"]].append(
                (date.fromisoformat(r["week_start"]), int(r["units_requested"]), int(r["donors_available"]))
            )
    for g in series:
        series[g].sort()
    return series


# ---------------------------------------------------------------------------
# Features - every hospital builds them the same way, so one shared model fits all.
# ---------------------------------------------------------------------------
FEATURE_NAMES = (["bias"] + [f"group_{g}" for g in BLOOD_GROUPS] +
                 ["season_sin", "season_cos", "dengue_season",
                  "last_week_vs_average", "donor_supply_ratio"])
N_FEATURES = len(FEATURE_NAMES)


def feature_vector(blood_group, target_week, history):
    """Features for predicting demand in `target_week` from the weeks before it.
    `history` = list of (week_start, demand, donors) strictly before target_week (>= 4 items).
    Returns (features, level) where level = recent 4-week average demand."""
    onehot = [1.0 if g == blood_group else 0.0 for g in BLOOD_GROUPS]
    wk = target_week.isocalendar()[1]
    level = max(sum(h[1] for h in history[-4:]) / 4, 0.5)
    x = np.array(
        [1.0] + onehot + [
            math.sin(2 * math.pi * wk / 52), math.cos(2 * math.pi * wk / 52),
            1.0 if is_dengue_season(target_week) else 0.0,
            history[-1][1] / level - 1.0,                 # was last week above/below average?
            min(history[-1][2] / level, 3.0) - 1.0,       # donors available vs demand
        ]
    )
    return x, level


def build_dataset(series):
    """Turn a hospital's history into train / validation sets.
    Each set is (X, y_units, level): features, actual units requested, recent average."""
    sets = {"train": ([], [], []), "val": ([], [], [])}
    for g, rows in series.items():
        for t in range(4, len(rows)):
            x, level = feature_vector(g, rows[t][0], rows[:t])
            part = sets["val" if t >= len(rows) - HOLDOUT_WEEKS else "train"]
            part[0].append(x); part[1].append(float(rows[t][1])); part[2].append(level)
    return tuple(tuple(np.array(a) for a in sets[k]) for k in ("train", "val"))
