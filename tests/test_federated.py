"""Federated learning: FedAvg maths, privacy boundary, training quality and the /forecast page."""
import numpy as np
import pytest

from federated import data, server
from federated.client import HospitalClient


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    """Never touch the real federated/hospitals or federated/output folders."""
    monkeypatch.setattr(data, "DATA_DIR", str(tmp_path / "hospitals"))
    monkeypatch.setattr(server, "OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setattr(server, "MODEL_PATH", str(tmp_path / "output" / "global_model.json"))


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    base = tmp_path_factory.mktemp("fl")
    mp.setattr(data, "DATA_DIR", str(base / "hospitals"))
    out = server.run_federated_training(rounds=30, save=False, log=lambda _m: None)
    mp.undo()
    return out


# ------------------------------------------------------------------ unit tests
def test_fedavg_is_weighted_by_sample_count():
    w = server.fedavg([(np.array([1.0, 1.0]), 100), (np.array([4.0, 0.0]), 300)])
    assert np.allclose(w, [3.25, 0.25])


def test_client_returns_only_weights_and_count():
    client = HospitalClient(data.HOSPITALS[0])
    update = client.fit(np.zeros(data.N_FEATURES))
    weights, n = update
    assert isinstance(weights, np.ndarray) and weights.shape == (data.N_FEATURES,)
    assert n == client.n_samples and isinstance(n, int)
    mae, n_val = client.evaluate(weights)
    assert isinstance(mae, float) and n_val > 0


def test_each_hospital_keeps_its_own_data_folder():
    for h in data.HOSPITALS:
        path = data.ensure_local_data(h)
        assert h["id"] in path
    assert len({data.hospital_dir(h["id"]) for h in data.HOSPITALS}) == len(data.HOSPITALS)


def test_privatize_clips_update_size():
    rng = np.random.default_rng(0)
    old = np.zeros(5)
    new = np.full(5, 10.0)
    out = server.privatize(new, old, clip_norm=1.0, noise_multiplier=0.0, rng=rng)
    assert np.linalg.norm(out - old) == pytest.approx(1.0)


# ------------------------------------------------------------- training quality
def test_training_reduces_error(result):
    assert result["history"][-1]["mae"] < result["history"][0]["mae"]


def test_federated_close_to_centralised(result):
    assert result["final_mae"] <= result["baselines"]["centralised_mae"] * 1.05


def test_small_hospital_gains_from_federation(result):
    small = min(result["baselines"]["local_only"], key=lambda b: next(
        h["samples"] for h in result["hospitals"] if h["name"] == b["hospital"]))
    assert small["mae_federated"] < small["mae_alone"]


def test_forecast_covers_every_blood_group(result):
    groups = result["forecast"]["groups"]
    assert set(groups) == set(data.BLOOD_GROUPS)
    assert all(g["predicted"] >= 0 for g in groups.values())


def test_saved_model_contains_no_raw_history():
    saved = server.run_federated_training(rounds=2, log=lambda _m: None)
    assert server.load_model()["weights"] == saved["weights"]
    text = open(server.MODEL_PATH, encoding="utf-8").read()
    assert "units_requested" not in text and "donors_available" not in text


# ------------------------------------------------------------------ web pages
FAKE_MODEL = {
    "trained_at": "2026-11-21T10:00:00", "algorithm": "FedAvg", "rounds": 3, "local_epochs": 5,
    "learning_rate": 0.2, "differential_privacy": {"enabled": False, "noise_multiplier": 0, "clip_norm": 1},
    "features": data.FEATURE_NAMES, "weights": [0.0] * data.N_FEATURES,
    "hospitals": [{"id": h["id"], "name": h["name"], "kind": h["kind"], "city": "Mysuru", "samples": 10}
                  for h in data.HOSPITALS],
    "history": [{"round": i, "mae": 4.0 - i * 0.3, "per_hospital": []} for i in (1, 2, 3)],
    "final_mae": 3.1,
    "baselines": {"centralised_mae": 3.0, "local_only": [
        {"hospital": h["name"], "mae_alone": 4.0, "mae_federated": 3.1} for h in data.HOSPITALS]},
    "forecast": {"city": "Mysuru", "week_start": "2026-11-16",
                 "groups": {g: {"predicted": 50.0, "recent_avg": 40.0} for g in data.BLOOD_GROUPS}},
}


def test_forecast_page_without_model(client):
    res = client.get("/forecast/")
    assert res.status_code == 200 and b"has not been trained yet" in res.data


def test_forecast_page_with_model(client, monkeypatch):
    import routes.forecast as fc
    monkeypatch.setattr(fc, "load_model", lambda: FAKE_MODEL)
    res = client.get("/forecast/")
    assert res.status_code == 200
    assert b"Shortage risk in Mysuru" in res.data and b"Federated Averaging" in res.data


def test_search_shows_shortage_alert(client, monkeypatch):
    import routes.forecast as fc
    monkeypatch.setattr(fc, "load_model", lambda: FAKE_MODEL)
    res = client.get("/search?blood_group=O-")
    assert b"AI forecast" in res.data and b"shortage risk for O-" in res.data


def test_only_admin_can_retrain(client, donor_client, admin_client):
    assert client.post("/forecast/train").status_code == 302           # -> login
    assert donor_client.post("/forecast/train").status_code == 403
    res = admin_client.post("/forecast/train", follow_redirects=True)
    assert res.status_code == 200 and b"Federated training finished" in res.data


# ---------------------------------------------------------- secure aggregation
from federated import secure_agg  # noqa: E402


def _parties(n=3):
    keys = {f"h{i}": secure_agg.KeyPair() for i in range(n)}
    return keys, {k: v.public_bytes for k, v in keys.items()}


def test_secure_aggregation_masks_cancel_exactly():
    keys, pubs = _parties()
    rng = np.random.default_rng(3)
    values = {k: rng.normal(0, 500, 16) for k in keys}
    masked = [secure_agg.mask_vector(values[k], k, keys[k], pubs, "round-1/weights") for k in keys]
    assert np.allclose(secure_agg.aggregate(masked), sum(values.values()), atol=1e-6)


def test_one_masked_update_reveals_nothing():
    keys, pubs = _parties()
    real = np.array([1.5, -2.0, 3.25])
    seen = secure_agg.decode(secure_agg.mask_vector(real, "h0", keys["h0"], pubs, "round-1/weights"))
    assert np.all(np.abs(seen - real) > 1e6)             # looks like random noise
    again = secure_agg.decode(secure_agg.mask_vector(real, "h0", keys["h0"], pubs, "round-2/weights"))
    assert not np.allclose(seen, again)                   # fresh masks every round


def test_missing_hospital_leaves_sum_unreadable():
    keys, pubs = _parties()
    masked = [secure_agg.mask_vector(np.ones(4), k, keys[k], pubs, "r") for k in keys]
    assert np.all(np.abs(secure_agg.aggregate(masked[:2]) - 2) > 1e6)   # needs every participant


def test_secure_training_matches_plain_fedavg():
    secure = server.run_federated_training(rounds=5, save=False, log=lambda _m: None)
    plain = server.run_federated_training(rounds=5, save=False, secure_aggregation=False, log=lambda _m: None)
    assert secure["secure_aggregation"]["enabled"] and not plain["secure_aggregation"]["enabled"]
    assert np.allclose(secure["weights"], plain["weights"], atol=1e-5)
    assert secure["forecast"]["groups"] == plain["forecast"]["groups"]
    demo = secure["secure_aggregation"]["demo_last_round"]
    assert all(abs(s - r) > 1e6 for s, r in zip(demo["server_received"], demo["real"]))
