"""Federated-learning SERVER: runs on the cloud (the Flask app's server).

One training round:
  1. send the current global weights to every hospital client
  2. each hospital trains locally and returns new weights + its sample count
  3. FedAvg: global = sum(n_k / n_total * weights_k)
  4. repeat for `rounds` rounds

The server only ever sees weight vectors, sample counts, validation-error
numbers and per-blood-group forecast totals - never a hospital's records.
With secure aggregation (on by default, see secure_agg.py) it does not even see
each hospital's weights or forecast: only masked vectors whose SUM is correct.
"""
import json
import os
from datetime import datetime

import numpy as np

from . import data, secure_agg
from .client import HospitalClient, train

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
MODEL_PATH = os.path.join(OUTPUT_DIR, "global_model.json")


def fedavg(updates):
    """Federated Averaging. `updates` = [(weights, n_samples), ...]."""
    total = sum(n for _, n in updates)
    return sum(w * (n / total) for w, n in updates)


def privatize(new_weights, old_weights, clip_norm, noise_multiplier, rng):
    """Optional differential-privacy step applied by each hospital before sending:
    clip the size of its update and add Gaussian noise, so a single record has
    limited influence on what the server receives."""
    delta = new_weights - old_weights
    norm = np.linalg.norm(delta)
    if norm > clip_norm:
        delta = delta * (clip_norm / norm)
    delta = delta + rng.normal(0.0, noise_multiplier * clip_norm, size=delta.shape)
    return old_weights + delta


def _weighted_eval(clients, weights):
    results = [c.evaluate(weights) for c in clients]
    total = sum(n for _, n in results)
    return sum(m * n for m, n in results) / total, [m for m, _ in results]


def run_federated_training(rounds=30, local_epochs=5, lr=0.2, dp_noise=0.0, clip_norm=1.0,
                           secure_aggregation=True, today=None, save=True, log=print):
    clients = [HospitalClient(h, local_epochs=local_epochs, lr=lr, today=today) for h in data.HOSPITALS]
    rng = np.random.default_rng(7)
    global_w = np.zeros(data.N_FEATURES)            # step 0: initial model sent to everyone
    # Key setup: the server relays every hospital's PUBLIC key to the others.
    public_keys = {c.id: c.public_key for c in clients}
    demo = None

    history = []
    for rnd in range(1, rounds + 1):
        updates, masked = [], []
        for c in clients:
            w, n = c.fit(global_w)                   # local training inside the hospital
            if dp_noise > 0:
                w = privatize(w, global_w, clip_norm, dp_noise, rng)
            if secure_aggregation:
                masked.append(c.masked_update(w, n, public_keys, rnd))   # unreadable on its own
                if c is clients[0]:
                    demo = {"hospital": c.hospital["name"], "real": (w * n)[:3].tolist(),
                            "server_received": secure_agg.decode(masked[-1])[:3].tolist()}
            else:
                updates.append((w, n))               # only weights + count travel to the server
        if secure_aggregation:
            summed = secure_agg.aggregate(masked)    # masks cancel: sum of n*w and sum of n
            global_w = summed[:-1] / summed[-1]      # = FedAvg, without seeing any single update
        else:
            global_w = fedavg(updates)               # aggregation on the cloud server
        mae, per_client = _weighted_eval(clients, global_w)
        history.append({"round": rnd, "mae": round(mae, 3), "per_hospital": [round(m, 3) for m in per_client]})
        log(f"Round {rnd:>2}: validation MAE = {mae:.2f} units/week  "
            + "  ".join(f"{c.hospital['name']}={m:.2f}" for c, m in zip(clients, per_client)))

    # ---- comparisons, for the report only -----------------------------------
    total_epochs = rounds * local_epochs
    local_only = []
    _, federated_own = _weighted_eval(clients, global_w)
    for c, fed_mae in zip(clients, federated_own):  # each hospital trains alone on its own data
        w = train(np.zeros(data.N_FEATURES), c.local_dataset(), total_epochs, lr)
        own_mae, _ = c.evaluate(w)
        local_only.append({"hospital": c.hospital["name"], "mae_alone": round(own_mae, 3),
                           "mae_federated": round(fed_mae, 3)})

    # "Centralised" pools every hospital's records in one place - exactly what
    # federated learning avoids. Computed here ONLY as a reference point.
    parts = [c.local_dataset() for c in clients]
    pooled = (np.vstack([p[0] for p in parts]), np.concatenate([p[1] for p in parts]),
              np.concatenate([p[2] for p in parts]))
    central_w = train(np.zeros(data.N_FEATURES), pooled, total_epochs, lr)
    central_mae, _ = _weighted_eval(clients, central_w)

    # ---- forecast: each hospital predicts locally and shares only totals ------
    forecast = {g: {"predicted": 0.0, "recent_avg": 0.0} for g in data.BLOOD_GROUPS}
    week_start = None
    if secure_aggregation:
        parts = [c.masked_forecast(global_w, public_keys) for c in clients]
        week_start = parts[0][1]
        total = secure_agg.aggregate([p[0] for p in parts])   # only the city-wide sum is revealed
        k = len(data.BLOOD_GROUPS)
        for i, g in enumerate(data.BLOOD_GROUPS):
            forecast[g] = {"predicted": float(total[i]), "recent_avg": float(total[k + i])}
    else:
        for c in clients:
            for g, f in c.forecast(global_w).items():
                forecast[g]["predicted"] += f["predicted"]
                forecast[g]["recent_avg"] += f["recent_avg"]
                week_start = f["week_start"]
    for g in forecast:
        forecast[g] = {k: round(v, 1) for k, v in forecast[g].items()}

    result = {
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "algorithm": "FedAvg",
        "rounds": rounds, "local_epochs": local_epochs, "learning_rate": lr,
        "differential_privacy": {"enabled": dp_noise > 0, "noise_multiplier": dp_noise, "clip_norm": clip_norm},
        "secure_aggregation": {
            "enabled": secure_aggregation, "scheme": secure_agg.SCHEME,
            # Demonstration only: in a real deployment the server never has the "real" values.
            "demo_last_round": ({"hospital": demo["hospital"],
                                 "real": [round(x, 2) for x in demo["real"]],
                                 "server_received": [round(x, 2) for x in demo["server_received"]]}
                                if demo else None),
        },
        "features": data.FEATURE_NAMES,
        "weights": [round(float(v), 6) for v in global_w],
        "hospitals": [{"id": c.id, "name": c.hospital["name"], "kind": c.hospital["kind"],
                       "city": c.hospital["city"], "samples": c.n_samples} for c in clients],
        "history": history,
        "final_mae": history[-1]["mae"],
        "baselines": {"local_only": local_only, "centralised_mae": round(central_mae, 3)},
        "forecast": {"city": "Mysuru", "week_start": week_start, "groups": forecast},
    }
    if save:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        with open(MODEL_PATH, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)
    return result


def load_model():
    """Return the last saved global model + metrics, or None if not trained yet."""
    try:
        with open(MODEL_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None
