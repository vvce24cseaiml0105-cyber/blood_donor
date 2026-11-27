"""Transparent donation log: recording, verification, tamper-evident audit chain and the live feed."""
from datetime import date, timedelta

import pytest

import audit
import database as db
from conftest import login


def q(app, sql, params=(), one=False):
    with app.app_context():
        return db.query(sql, params, one=one)


def donor_login(app, blood_group):
    """Log in as a sample donor of the given blood group; returns (client, donor_row)."""
    donor = q(app, """SELECT d.*, u.email FROM donors d JOIN users u ON u.id = d.user_id
                      WHERE d.blood_group = %s AND u.email LIKE 'test.donor%%' ORDER BY d.id LIMIT 1""",
              (blood_group,), one=True)
    if not donor:
        pytest.skip(f"no sample {blood_group} donor")
    c = app.test_client()
    login(c, donor["email"], "Donor@123")
    return c, donor


def request_id(app, patient):
    return q(app, "SELECT id FROM blood_requests WHERE patient_name = %s", (patient,), one=True)["id"]


def test_donation_for_a_request_is_logged_publicly_then_verified(app, admin_client):
    c, donor = donor_login(app, "O-")
    rid = request_id(app, "Test Patient B")  # B+ request: O- can give to it
    day = (date.today() - timedelta(days=1)).isoformat()
    res = c.post("/dashboard/donation", data={"donation_date": day, "hospital_name": "K.R. Hospital (Mysore Medical College)",
                                              "request_id": str(rid)})
    assert res.status_code == 302

    dn = q(app, "SELECT * FROM donations WHERE donor_id = %s ORDER BY id DESC LIMIT 1", (donor["id"],), one=True)
    assert dn["status"] == "Pending" and dn["request_id"] == rid and dn["donor_code"] == audit.donor_code(donor["id"])
    after = q(app, "SELECT availability, total_donations FROM donors WHERE id = %s", (donor["id"],), one=True)
    assert after["availability"] == "Unavailable"

    with app.app_context():
        feed = audit.public_feed()
    text = feed[0]["summary"]
    assert f"request #{rid}" in text and "awaiting verification" in text
    assert donor["full_name"] not in text and "Test Patient B" not in text  # pseudonymous + initials only

    admin_client.post(f"/admin/donations/{dn['id']}/verify")
    assert q(app, "SELECT status FROM donations WHERE id = %s", (dn["id"],), one=True)["status"] == "Verified"
    with app.app_context():
        recent = [e["summary"] for e in audit.public_feed(limit=2)]
        assert any("verified by an administrator" in s for s in recent)
        assert any(f"request #{rid} fulfilled" in s for s in recent)   # 1 unit needed, 1 received
        assert audit.verify_chain()["ok"]


def test_rejecting_a_donation_undoes_donor_totals(app, admin_client):
    c, donor = donor_login(app, "A+")
    before = q(app, "SELECT total_donations, last_donation_date FROM donors WHERE id = %s", (donor["id"],), one=True)
    c.post("/dashboard/donation", data={"donation_date": date.today().isoformat(), "hospital_name": "JSS Hospital"})
    dn = q(app, "SELECT id FROM donations WHERE donor_id = %s ORDER BY id DESC LIMIT 1", (donor["id"],), one=True)
    admin_client.post(f"/admin/donations/{dn['id']}/reject")
    after = q(app, "SELECT total_donations, last_donation_date FROM donors WHERE id = %s", (donor["id"],), one=True)
    assert after["total_donations"] == before["total_donations"]
    assert after["last_donation_date"] == before["last_donation_date"]


def test_incompatible_request_is_refused(app):
    c, donor = donor_login(app, "AB+")  # AB+ can only give to AB+
    rid = request_id(app, "Test Patient A")  # O- request
    count = q(app, "SELECT COUNT(*) AS n FROM donations", one=True)["n"]
    res = c.post("/dashboard/donation", data={"donation_date": date.today().isoformat(),
                                              "hospital_name": "JSS Hospital", "request_id": str(rid)},
                 follow_redirects=True)
    assert b"not a general match" in res.data
    assert q(app, "SELECT COUNT(*) AS n FROM donations", one=True)["n"] == count


def test_hospital_is_required(app):
    c, _ = donor_login(app, "B+")
    res = c.post("/dashboard/donation", data={"donation_date": date.today().isoformat()}, follow_redirects=True)
    assert b"Enter the hospital" in res.data


def test_login_is_logged_privately(app):
    c, donor = donor_login(app, "O+")
    with app.app_context():
        mine = audit.user_activity(donor["user_id"])
        public = audit.public_feed(limit=200)
    assert any(a["event_type"] == "auth.login" and not a["is_public"] for a in mine)
    assert all(e["event_type"] != "auth.login" for e in public)
    page = c.get("/dashboard/?tab=donations")
    assert b"My activity log" in page.data and b"Logged in" in page.data


def test_tampering_breaks_the_chain(app):
    with app.app_context():
        audit.log_event("test.event", "original text", actor={"id": None, "role": "public"})
        row = db.query("SELECT id, summary FROM activity_log ORDER BY id DESC LIMIT 1", one=True)
        db.execute("UPDATE activity_log SET summary = 'edited text' WHERE id = %s", (row["id"],))
        broken = audit.verify_chain()
        db.execute("UPDATE activity_log SET summary = %s WHERE id = %s", (row["summary"], row["id"]))
        assert broken["ok"] is False and broken["broken_at"] == row["id"]
        assert audit.verify_chain()["ok"] is True


def test_live_page_and_api(client):
    page = client.get("/live")
    assert page.status_code == 200 and b"Live blood status" in page.data
    data = client.get("/api/live").get_json()
    assert set(data["snapshot"]["available"]) == {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}
    assert data["chain"]["ok"] is True
    newest = data["events"][0]["id"] if data["events"] else 0
    assert client.get(f"/api/live?after={newest}").get_json()["events"] == []


def test_new_emergency_request_appears_in_live_feed(app, client):
    client.post("/emergency/", data={
        "patient_name": "Lakshmi Devi", "blood_group": "O-", "hospital_name": "Cheluvamba Hospital",
        "city": "Mysuru", "contact_number": "9876543210",
        "required_date": (date.today() + timedelta(days=1)).isoformat(), "urgency": "Critical", "consent": "1"})
    events = client.get("/api/live").get_json()["events"]
    assert any("Cheluvamba Hospital" in e["summary"] and "L. D." in e["summary"] for e in events)
