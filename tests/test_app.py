"""Integration tests: every major feature against a real MySQL test database."""
from datetime import date, timedelta

import database as db
from app import create_app
from conftest import login

NEW_DONOR = {
    "full_name": "Integration Tester", "age": "30", "gender": "Male", "blood_group": "AB-",
    "phone": "9123456780", "email": "integration@example.com", "city": "Saragur",
    "availability": "Available", "password": "Testing123", "confirm_password": "Testing123", "share_contact": "1",
}


def q(app, sql, params=()):
    with app.app_context():
        return db.query(sql, params)


# ---------------------------------------------------------------- public pages
def test_home_page_shows_live_stats(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"Every Drop Counts." in res.data
    assert b"Sample testimonials" in res.data
    assert b'data-count="16"' in res.data  # 16 sample donors


def test_security_headers(client):
    res = client.get("/")
    assert res.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in res.headers["Content-Security-Policy"]


def test_health_check(client):
    res = client.get("/health")
    assert res.status_code == 200 and res.get_json()["database"] == "ok"


def test_404_page(client):
    assert client.get("/does-not-exist").status_code == 404


# ---------------------------------------------------------------- search
def test_search_returns_real_matches(client):
    data = client.get("/api/donors?blood_group=O%2B&city=Mysuru").get_json()
    names = {d["full_name"] for d in data["donors"]}
    assert names == {"Test Donor Arjun"}
    assert all(d["blood_group"] == "O+" and d["city"] == "Mysuru" for d in data["donors"])


def test_search_town_and_availability(client):
    data = client.get("/api/donors?city=Mysuru&availability=Available").get_json()
    assert data["count"] == 4
    assert all(d["availability"] == "Available" and d["city"] == "Mysuru" for d in data["donors"])


def test_search_is_restricted_to_mysuru_district(app, client):
    import karnataka
    everyone = client.get("/api/donors").get_json()
    assert everyone["count"] > 0 and all(d["city"] in karnataka.MYSURU_TOWNS for d in everyone["donors"])
    # a donor stored outside the service area is never returned
    with app.app_context():
        import database as db
        db.execute("UPDATE donors SET city = 'Bengaluru' WHERE phone = '9000000002'")
        try:
            data = client.get("/api/donors").get_json()
            assert all(d["city"] != "Bengaluru" for d in data["donors"])
            assert client.get("/api/donors?city=Bengaluru").get_json()["count"] == data["count"]  # filter ignored
        finally:
            db.execute("UPDATE donors SET city = 'Mysuru' WHERE phone = '9000000002'")


def test_search_compatible_groups(client):
    data = client.get("/api/donors?blood_group=A%2B&compatible=1&city=Mysuru").get_json()
    groups = {d["blood_group"] for d in data["donors"]}
    assert groups <= {"A+", "A-", "O+", "O-"} and "O+" in groups and "A+" in groups


def test_search_no_results(client):
    res = client.get("/search/results?blood_group=AB-&city=Mysuru")
    assert b"No donors found" in res.data


def test_search_sql_injection_is_harmless(client):
    data = client.get("/api/donors?city=' OR '1'='1").get_json()
    assert data["filters"]["city"] == ""  # not a known town: ignored, never put into SQL
    assert data["count"] == client.get("/api/donors").get_json()["count"]


def test_contacts_hidden_for_anonymous(client):
    data = client.get("/api/donors?city=Mysuru").get_json()
    assert all(d["phone"] is None and d["email"] is None for d in data["donors"])
    assert b"9000000001" not in client.get("/search?city=Mysuru").data


def test_contacts_visible_only_with_consent(donor_client):
    data = donor_client.get("/api/donors?city=Nanjangud").get_json()
    by_name = {d["full_name"]: d for d in data["donors"]}
    assert by_name["Test Donor Vikram"]["phone"] == "9000000005"  # consented
    assert by_name["Test Donor Sneha"]["phone"] is None             # did not consent


# ---------------------------------------------------------------- registration
def test_register_success_hashes_password(app, client):
    res = client.post("/register", data=NEW_DONOR)
    assert res.status_code == 302 and "/login" in res.headers["Location"]
    row = q(app, "SELECT u.password_hash, d.city FROM users u JOIN donors d ON d.user_id = u.id WHERE u.email = %s",
            ("integration@example.com",))[0]
    assert row["password_hash"] != "Testing123" and row["password_hash"].startswith(("scrypt:", "pbkdf2:"))
    assert row["city"] == "Saragur"


def test_register_duplicate_email_rejected(client):
    res = client.post("/register", data=dict(NEW_DONOR, email="test.donor02@example.com"))
    assert res.status_code == 400
    assert b"already exists" in res.data


def test_register_validation_errors(client):
    res = client.post("/register", data=dict(NEW_DONOR, email="x2@example.com", age="70", confirm_password="nope"))
    assert res.status_code == 400
    assert b"between 18 and 65" in res.data and b"Passwords do not match" in res.data


# ---------------------------------------------------------------- login / session
def test_login_wrong_password(client):
    res = login(client, "test.donor01@example.com", "wrong-pass1")
    assert res.status_code == 401 and b"Invalid email or password" in res.data


def test_login_logout_flow(client):
    res = login(client, "test.donor01@example.com", "Donor@123")
    assert res.status_code == 302 and res.headers["Location"].endswith("/dashboard/")
    assert client.get("/dashboard/").status_code == 200
    client.post("/logout")
    assert client.get("/dashboard/").status_code == 302


def test_dashboard_requires_login(client):
    res = client.get("/dashboard/")
    assert res.status_code == 302 and "/login" in res.headers["Location"]


# ---------------------------------------------------------------- donor dashboard
def test_donor_updates_profile_and_availability(app, donor_client):
    res = donor_client.post("/dashboard/profile", data={
        "full_name": "Test Donor Arjun", "age": "28", "gender": "Male", "blood_group": "O+",
        "phone": "9000000001", "email": "test.donor01@example.com", "city": "Mysuru",
        "availability": "Available", "share_contact": "1"})
    assert res.status_code == 302
    assert q(app, "SELECT age FROM donors WHERE phone = '9000000001'")[0]["age"] == 28
    donor_client.post("/dashboard/availability", data={"availability": "Unavailable"})
    assert q(app, "SELECT availability FROM donors WHERE phone = '9000000001'")[0]["availability"] == "Unavailable"
    donor_client.post("/dashboard/availability", data={"availability": "Available"})


def test_donor_logs_donation(app, donor_client):
    before = q(app, "SELECT total_donations FROM donors WHERE phone = '9000000001'")[0]["total_donations"]
    donor_client.post("/dashboard/donation", data={"donation_date": date.today().isoformat(),
                                                 "hospital_name": "K.R. Hospital (Mysore Medical College)"})
    after = q(app, "SELECT total_donations, last_donation_date FROM donors WHERE phone = '9000000001'")[0]
    assert after["total_donations"] == before + 1 and after["last_donation_date"] == date.today()


def test_donor_cannot_access_admin(donor_client):
    assert donor_client.get("/admin/").status_code == 403


# ---------------------------------------------------------------- emergency requests
def test_emergency_request_is_unverified(app, client):
    res = client.post("/emergency/", data={
        "patient_name": "Integration Patient", "blood_group": "B-", "hospital_name": "Test Hospital",
        "city": "Hunsur", "contact_number": "9876501234", "urgency": "High", "consent": "1",
        "required_date": (date.today() + timedelta(days=2)).isoformat(), "additional_info": "2 units"})
    assert res.status_code == 302
    row = q(app, "SELECT status FROM blood_requests WHERE patient_name = 'Integration Patient'")[0]
    assert row["status"] == "Unverified"
    page = client.get("/emergency/").data
    assert b"Integration Patient" in page and b"Unverified" in page


def test_emergency_request_validation(client):
    res = client.post("/emergency/", data={"patient_name": "", "blood_group": "Z"})
    assert res.status_code == 400


# ---------------------------------------------------------------- admin
def test_admin_dashboard_tabs(admin_client):
    for tab in ("overview", "donors", "users", "requests"):
        assert admin_client.get(f"/admin/?tab={tab}").status_code == 200
    assert b"Blood group distribution" in admin_client.get("/admin/").data


def test_admin_filters_donors(admin_client):
    res = admin_client.get("/admin/?tab=donors&blood_group=O-")
    assert b"Test Donor Kavya" in res.data and b"Test Donor Arjun" not in res.data


def test_admin_edit_verify_and_delete(app, admin_client):
    donor = q(app, "SELECT id FROM donors WHERE phone = '9000000003'")[0]
    res = admin_client.post(f"/admin/donors/{donor['id']}/edit", data={
        "full_name": "Test Donor Rahul", "age": "24", "gender": "Male", "blood_group": "B+",
        "phone": "9000000003", "email": "test.donor03@example.com", "city": "Hunsur",
        "availability": "Available", "share_contact": "1"})
    assert res.status_code == 302
    assert q(app, "SELECT city FROM donors WHERE id = %s", (donor["id"],))[0]["city"] == "Hunsur"

    req = q(app, "SELECT id FROM blood_requests WHERE patient_name = 'Test Patient A'")[0]
    admin_client.post(f"/admin/requests/{req['id']}/status", data={"status": "Verified"})
    row = q(app, "SELECT status, verified_by FROM blood_requests WHERE id = %s", (req["id"],))[0]
    assert row["status"] == "Verified" and row["verified_by"] is not None

    admin_client.post(f"/admin/donors/{donor['id']}/delete")
    assert q(app, "SELECT 1 FROM donors WHERE id = %s", (donor["id"],)) == ()
    assert q(app, "SELECT 1 FROM users WHERE email = 'test.donor03@example.com'") == ()


def test_admin_can_disable_user(app, admin_client, client):
    user = q(app, "SELECT id FROM users WHERE email = 'test.donor16@example.com'")[0]
    admin_client.post(f"/admin/users/{user['id']}/toggle")
    res = login(client, "test.donor16@example.com", "Donor@123")
    assert b"deactivated" in res.data
    assert "Test Donor Nisha" not in {d["full_name"] for d in client.get("/api/donors").get_json()["donors"]}


# ---------------------------------------------------------------- CSRF
def test_csrf_blocks_forged_post(app):
    cfg = dict(app.config)
    csrf_app = create_app("testing")
    csrf_app.config.update(WTF_CSRF_ENABLED=True, DB_NAME=cfg["DB_NAME"])
    res = csrf_app.test_client().post("/login", data={"email": "a@b.co", "password": "x"})
    assert res.status_code == 400 and b"Session expired" in res.data


def test_db_check_constraint(app):
    import pymysql
    import pytest
    with app.app_context():
        with pytest.raises(pymysql.err.MySQLError):
            db.execute("UPDATE donors SET age = 10 WHERE phone = '9000000001'")


# ---------------------------------------------------------- Mysuru hospital map
def test_hospital_map_shows_only_mysuru_hospitals(client):
    import karnataka
    res = client.get("/mysuru")
    assert res.status_code == 200
    assert b"Hospitals in Mysuru" in res.data
    for h in karnataka.MYSURU_HOSPITALS:
        assert h["name"].encode() in res.data.replace(b"&amp;", b"&")
    assert b"Victoria Hospital" not in res.data and b"Bengaluru Urban" not in res.data


def test_old_karnataka_address_redirects(client):
    res = client.get("/karnataka")
    assert res.status_code == 301 and res.headers["Location"].endswith("/mysuru")


def test_hospital_suggestions_are_mysuru_only(client):
    import karnataka
    res = client.get("/emergency/")
    assert b'id="ka-hospitals"' in res.data
    assert set(karnataka.hospital_names()) == {h["name"] for h in karnataka.MYSURU_HOSPITALS}
