"""Pytest fixtures. Integration tests run against a separate MySQL database
(TEST_DB_NAME, default `blood_donor_finder_test`) that is dropped and rebuilt
for every test session - your real `blood_donor_finder` data is never touched."""
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import database as db  # noqa: E402
from app import create_app  # noqa: E402


def _mysql_available(cfg):
    try:
        db._connect(cfg, with_db=False).close()
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="session")
def app():
    application = create_app("testing")
    if not _mysql_available(application.config):
        pytest.skip("MySQL is not reachable with the DB_* settings in .env - skipping integration tests")
    assert application.config["DB_NAME"] != "blood_donor_finder", "Refusing to run tests on the main database"
    db.init_db(application.config, seed=True, drop=True)
    yield application
    conn = db._connect(application.config, with_db=False)
    with conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{application.config['DB_NAME']}`")
    conn.close()


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, email, password):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=False)


@pytest.fixture()
def admin_client(app):
    c = app.test_client()
    login(c, app.config["ADMIN_EMAIL"], app.config["ADMIN_PASSWORD"])
    return c


@pytest.fixture()
def donor_client(app):
    c = app.test_client()
    login(c, "test.donor01@example.com", "Donor@123")
    return c
