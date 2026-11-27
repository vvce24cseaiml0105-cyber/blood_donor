"""Donor finders, login history, units donated and blood stock (units left)."""
from datetime import date, timedelta

import database as db
from conftest import login

FINDER = {"full_name": "Kiran Rao", "phone": "9845012345", "email": "finder@example.com",
          "city": "Mysuru", "password": "Finder123", "confirm_password": "Finder123"}


def q(app, sql, params=(), one=False):
    with app.app_context():
        return db.query(sql, params, one=one)


def run(app, sql, params=()):
    with app.app_context():
        return db.execute(sql, params)


def available(app, group):
    return q(app, """SELECT COUNT(*) AS n FROM blood_units
                     WHERE blood_group = %s AND status = 'Available' AND expires_on >= CURDATE()""",
             (group,), one=True)["n"]


# ------------------------------------------------------------ finders + login history
def test_finder_registers_logs_in_and_out_and_is_recorded(app):
    c = app.test_client()
    res = c.post("/register/finder", data=FINDER)
    assert res.status_code == 302
    user = q(app, "SELECT id, role FROM users WHERE email = %s", (FINDER["email"],), one=True)
    assert user["role"] == "finder"

    c.post("/login", data={"email": FINDER["email"], "password": "wrong-password1"})
    res = login(c, FINDER["email"], FINDER["password"])
    assert res.headers["Location"].endswith("/finder/")
    c.post("/logout")

    events = [r["event"] for r in q(app, "SELECT event FROM login_history WHERE email = %s ORDER BY id",
                                    (FINDER["email"],))]
    assert events == ["failed_login", "login", "logout"]
    view = q(app, "SELECT full_name, role FROM v_login_history WHERE email = %s AND event = 'login'",
             (FINDER["email"],), one=True)
    assert view["full_name"] == "Kiran Rao" and view["role"] == "finder"


def test_finder_dashboard_and_contact_access(app):
    c = app.test_client()
    login(c, FINDER["email"], FINDER["password"])
    page = c.get("/finder/")
    assert page.status_code == 200 and b"My login history" in page.data and b"Logged in" in page.data
    data = c.get("/api/donors?city=Nanjangud").get_json()
    assert any(d["contact_visible"] for d in data["donors"])   # finders see consenting donors' contacts
    assert c.get("/dashboard/").status_code == 403              # but not the donor dashboard


def test_finder_outside_mysuru_is_refused(client):
    res = client.post("/register/finder", data=dict(FINDER, email="far@example.com", city="Bengaluru"))
    assert res.status_code == 400 and b"Mysuru district only" in res.data


def test_admin_sees_login_history(admin_client):
    res = admin_client.get("/admin/?tab=logins")
    assert res.status_code == 200 and b"Login history" in res.data and b"failed login" in res.data


# ------------------------------------------------------------ units donated -> stock
def test_verified_donation_adds_one_unit_to_stock(app, admin_client):
    donor = q(app, """SELECT d.id, u.email FROM donors d JOIN users u ON u.id = d.user_id
                      WHERE d.blood_group = 'B-' ORDER BY d.id LIMIT 1""", one=True)
    c = app.test_client()
    login(c, donor["email"], "Donor@123")
    before = available(app, "B-")
    c.post("/dashboard/donation", data={"donation_date": date.today().isoformat(), "hospital_name": "JSS Hospital"})
    dn = q(app, "SELECT id FROM donations WHERE donor_id = %s ORDER BY id DESC LIMIT 1", (donor["id"],), one=True)
    assert available(app, "B-") == before                 # pending donations are not stock yet
    admin_client.post(f"/admin/donations/{dn['id']}/verify")
    assert available(app, "B-") == before + 1
    unit = q(app, "SELECT * FROM blood_units WHERE donation_id = %s", (dn["id"],), one=True)
    assert unit["hospital_name"] == "JSS Hospital" and unit["expires_on"] == date.today() + timedelta(days=35)
    totals = q(app, "SELECT units_recorded, units_verified FROM v_donor_units WHERE donor_id = %s",
               (donor["id"],), one=True)
    assert totals["units_verified"] >= 1


def test_admin_adds_and_issues_stock(app, admin_client):
    before = available(app, "O-")
    admin_client.post("/admin/stock/add", data={"blood_group": "O-", "hospital_name": "K.R. Hospital (Mysore Medical College)",
                                                "units": "3", "collected_on": date.today().isoformat()})
    assert available(app, "O-") == before + 3
    # a new O- request needing 4 units
    admin_client.post("/emergency/", data={
        "patient_name": "Stock Patient", "blood_group": "O-", "hospital_name": "K.R. Hospital (Mysore Medical College)",
        "city": "Mysuru", "contact_number": "9876500031", "urgency": "Critical", "units_needed": "4", "consent": "1",
        "required_date": (date.today() + timedelta(days=1)).isoformat()})
    rid = q(app, "SELECT id FROM blood_requests WHERE patient_name = 'Stock Patient'", one=True)["id"]
    res = admin_client.post("/admin/stock/issue", data={"request_id": str(rid), "units": "2"}, follow_redirects=True)
    assert b"issued to request" in res.data
    assert available(app, "O-") == before + 1
    assert q(app, "SELECT COUNT(*) AS n FROM blood_units WHERE issued_request_id = %s", (rid,), one=True)["n"] == 2
    # cannot issue more than the request still needs, or more than is in stock
    res = admin_client.post("/admin/stock/issue", data={"request_id": str(rid), "units": "5"}, follow_redirects=True)
    assert b"needs only 2 more unit" in res.data
    if available(app, "O-") < 2:
        res = admin_client.post("/admin/stock/issue", data={"request_id": str(rid), "units": "2"}, follow_redirects=True)
        assert b"in stock - cannot issue" in res.data


def test_expired_units_do_not_count_and_can_be_discarded(app, admin_client):
    before = available(app, "AB-")
    old = (date.today() - timedelta(days=40)).isoformat()
    admin_client.post("/admin/stock/add", data={"blood_group": "AB-", "hospital_name": "JSS Hospital",
                                                "units": "2", "collected_on": old})
    assert available(app, "AB-") == before                # already past 35 days
    admin_client.post("/admin/stock/discard-expired")
    assert q(app, """SELECT COUNT(*) AS n FROM blood_units WHERE blood_group = 'AB-'
                     AND status = 'Available' AND expires_on < CURDATE()""", one=True)["n"] == 0


def test_stock_validation(app, admin_client):
    res = admin_client.post("/admin/stock/add", data={"blood_group": "O+", "hospital_name": "Unknown Hospital",
                                                      "units": "1", "collected_on": date.today().isoformat()},
                            follow_redirects=True)
    assert b"Choose a Mysuru hospital" in res.data


def test_stock_shows_on_live_page_and_views(app, admin_client, client):
    data = client.get("/api/live").get_json()["snapshot"]
    assert data["units_total"] == sum(data["units"].values())
    assert admin_client.get("/admin/?tab=stock").status_code == 200
    rows = q(app, "SELECT * FROM v_blood_stock")
    assert rows and {"units_available", "units_issued", "expiring_in_7_days"} <= set(rows[0])
