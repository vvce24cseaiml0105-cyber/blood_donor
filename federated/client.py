"""Federated-learning CLIENT: the code that runs inside one hospital.

A client holds the hospital's private data and exposes only three operations
(the same shape as a Flower `NumPyClient`):

    fit(global_weights)      -> (new_weights, n_samples)   # local training
    evaluate(global_weights) -> (mae_units, n_samples)     # a single number
    forecast(global_weights) -> {blood_group: totals}      # aggregate numbers

Raw records (weekly demand, donor counts) never leave this object - only
model weights, sample counts and aggregate numbers are returned.
"""
import numpy as np

from . import data, secure_agg


# ---- the shared model --------------------------------------------------------
# Predicted units next week = recent 4-week average * (1 + weights . features)
# The weights are learned with linear regression (least squares, gradient
# descent). All-zero weights simply predict "same as the recent average".
def predict_units(weights, X, level):
    return np.maximum(level * (1.0 + X @ weights), 0.0)


def gradient(weights, X, y_units, level):
    """Gradient of the mean squared error on the multiplier (y / level - 1)."""
    target = y_units / level - 1.0
    return 2.0 / len(target) * X.T @ (X @ weights - target)


def train(weights, dataset, epochs, lr):
    X, y, level = dataset
    w = weights.copy()
    for _ in range(epochs):
        w -= lr * gradient(w, X, y, level)
    return w


def mae_units(weights, dataset):
    """Mean absolute error in blood units per week."""
    X, y, level = dataset
    return float(np.mean(np.abs(predict_units(weights, X, level) - y)))


class HospitalClient:
    def __init__(self, hospital, local_epochs=5, lr=0.2, today=None):
        self.hospital = hospital
        self.id = hospital["id"]
        self.local_epochs = local_epochs
        self.lr = lr
        data.ensure_local_data(hospital, today=today)
        # ---- private: never returned to the server ----
        self._series = data.load_local_history(self.id)
        self._train, self._val = data.build_dataset(self._series)
        # Secure aggregation key pair: the private half never leaves the hospital.
        self._keys = secure_agg.KeyPair()

    @property
    def public_key(self):
        """Published to the other hospitals (through the server) for secure aggregation."""
        return self._keys.public_bytes

    def masked_update(self, weights, n_samples, peer_keys, rnd):
        """Secure aggregation: send [n*w..., n] hidden under pairwise masks.
        Alone it looks like random numbers; only the sum over all hospitals is meaningful."""
        vector = np.append(weights * n_samples, n_samples)
        return secure_agg.mask_vector(vector, self.id, self._keys, peer_keys, f"round-{rnd}/weights")

    def masked_forecast(self, weights, peer_keys):
        """Forecast totals per blood group, masked so the server learns only the city-wide sum."""
        f = self.forecast(weights)
        vector = ([f[g]["predicted"] for g in data.BLOOD_GROUPS]
                  + [f[g]["recent_avg"] for g in data.BLOOD_GROUPS])
        week_start = next(iter(f.values()))["week_start"]
        return secure_agg.mask_vector(vector, self.id, self._keys, peer_keys, "forecast"), week_start

    @property
    def n_samples(self):
        return len(self._train[1])

    def fit(self, global_weights):
        """Train the global model on local data and return ONLY the new weights."""
        return train(global_weights, self._train, self.local_epochs, self.lr), self.n_samples

    def evaluate(self, weights):
        """Validation error on this hospital's held-out weeks - one number, no records."""
        return mae_units(weights, self._val), len(self._val[1])

    def forecast(self, weights):
        """Predict next week's units per blood group locally; share only the totals."""
        out = {}
        for g, rows in self._series.items():
            next_week = rows[-1][0] + (rows[1][0] - rows[0][0])
            x, level = data.feature_vector(g, next_week, rows)
            out[g] = {"predicted": float(predict_units(weights, x, level)),
                      "recent_avg": level, "week_start": next_week.isoformat()}
        return out

    # Used only for the comparison baselines in the report.
    def local_dataset(self):
        return self._train
