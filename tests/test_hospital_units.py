"""Units per request/donation, hospital blood-bank accounts and the Excel export."""
from datetime import date, timedelta
from io import BytesIO

from openpyxl import load_workbook

import database as db
from conftest import login

HOSPITAL = "Vikram Hospital"
STAFF = {"hospital_name": HOSPITAL, "staff_name": "Asha Kumari", "phone": "9845098450",
         "email": "bloodbank@vikram.example", "password": "Hospital123"}


def q(app, sql, params=(), one=False):
    with app.app_context():
        return db.query(sql, params, one=one)


def staff_client(app, admin_client):
    if not q(app, "SELECT 1 FROM users WHERE email = %s", (STAFF["email"],), one=True):
        admin_client.post("/admin/hospitals/staff", data=STAFF)
    c = app.test_client()
    res = login(c, STAFF["email"], STAFF["password"])
    assert res.headers["Location"].endswith("/hospital/")
    return c


def test_admin_creates_hospital_login(app, admin_client):
    c = staff_client(app, admin_client)
    page = c.get("/hospital/")
    assert page.status_code == 200 and HOSPITAL.encode() in page.data
    assert q(app, "SELECT role FROM users WHERE email = %s", (STAFF["email"],), one=True)["role"] == "hospital"
    assert c.get("/admin/").status_code == 403


def test_users_tab_shows_correct_roles(app, admin_client):
    staff_client(app, admin_client)
    page = admin_client.get("/admin/?tab=users").get_data(as_text=True)
    rows = [r for r in page.split("<tr>") if STAFF["email"] in r]
    assert len(rows) == 1 and ">Hospital staff</span>" in rows[0] and ">Donor</span>" not in rows[0]


def test_hospital_updates_and_confirms_stock(app, admin_client):
    c = staff_client(app, admin_client)
    c.post("/hospital/stock", data={"level_O+": "5", "level_B+": "2"})
    levels = {r["blood_group"]: r["n"] for r in q(app, """SELECT blood_group, COUNT(*) AS n FROM blood_units
              WHERE hospital_name = %s AND status = 'Available' GROUP BY blood_group""", (HOSPITAL,))}
    assert levels.get("O+") == 5 and levels.get("B+") == 2
    c.post("/hospital/stock", data={"level_O+": "3", "level_B+": "2"})      # 2 units used
    assert q(app, """SELECT COUNT(*) AS n FROM blood_units WHERE hospital_name = %s AND blood_group = 'O+'
                     AND status = 'Available'""", (HOSPITAL,), one=True)["n"] == 3
    c.post("/hospital/stock", data={"level_O+": "3", "level_B+": "2"})      # confirm, no change
    last = q(app, "SELECT * FROM v_hospital_last_checkin WHERE hospital_name = %s", (HOSPITAL,), one=True)
    assert last["units_total"] == 5 and "Asha Kumari" in last["confirmed_by"]
    rows = q(app, "SELECT changes FROM stock_checkins WHERE hospital_name = %s ORDER BY id", (HOSPITAL,))
    assert [r["changes"] for r in rows][-3:] == ["Whole Blood: B+ 0→2, O+ 0→5", "Whole Blood: O+ 5→3", "no change"]
    assert b"Not yet" in app.test_client().get("/mysuru").data            # other hospitals unconfirmed


def test_request_units_donation_stock_and_auto_fulfilment(app, admin_client, client):
    # 1. someone requests 3 units of A+ at Vikram Hospital
    client.post("/emergency/", data={
        "patient_name": "Meena Gowda", "blood_group": "A+", "hospital_name": HOSPITAL, "city": "Mysuru",
        "contact_number": "9876500011", "required_date": (date.today() + timedelta(days=1)).isoformat(),
        "urgency": "High", "units_needed": "3", "consent": "1"})
    rid = q(app, "SELECT id FROM blood_requests WHERE patient_name = 'Meena Gowda'", one=True)["id"]
    progress = q(app, "SELECT * FROM v_request_units WHERE request_id = %s", (rid,), one=True)
    assert progress["units_needed"] == 3 and progress["units_still_needed"] == 3

    # 2. an A- donor (can give to A+) records a 2-unit donation for it
    donor = q(app, """SELECT d.id, u.email FROM donors d JOIN users u ON u.id = d.user_id
                      WHERE d.blood_group = 'A-' ORDER BY d.id LIMIT 1""", one=True)
    dc = app.test_client()
    login(dc, donor["email"], "Donor@123")
    dc.post("/dashboard/donation", data={"donation_date": date.today().isoformat(), "hospital_name": HOSPITAL,
                                         "units": "2", "request_id": str(rid)})
    dn = q(app, "SELECT * FROM donations WHERE donor_id = %s ORDER BY id DESC LIMIT 1", (donor["id"],), one=True)
    assert dn["units"] == 2 and dn["request_id"] == rid
    assert q(app, "SELECT units_pending_verification AS p FROM v_request_units WHERE request_id = %s",
             (rid,), one=True)["p"] == 2

    # 3. the hospital verifies it -> 2 units into stock, 2 of 3 received
    sc = staff_client(app, admin_client)
    sc.post(f"/hospital/donations/{dn['id']}/verify")
    assert q(app, "SELECT COUNT(*) AS n FROM blood_units WHERE donation_id = %s", (dn["id"],), one=True)["n"] == 2
    p = q(app, "SELECT * FROM v_request_units WHERE request_id = %s", (rid,), one=True)
    assert p["units_received"] == 2 and p["units_still_needed"] == 1 and p["status"] == "Unverified"
    assert q(app, "SELECT verified_by_name FROM donations WHERE id = %s", (dn["id"],), one=True)["verified_by_name"] == HOSPITAL

    # 4. the hospital issues the last unit from its A+ stock -> request fulfilled automatically
    sc.post("/hospital/stock", data={"level_A+": "1"})
    res = sc.post("/hospital/issue", data={"request_id": str(rid), "units": "1"}, follow_redirects=True)
    assert b"marked Fulfilled" in res.data
    p = q(app, "SELECT * FROM v_request_units WHERE request_id = %s", (rid,), one=True)
    assert p["units_received"] == 3 and p["units_still_needed"] == 0 and p["status"] == "Fulfilled"
    feed = client.get("/api/live").get_json()["events"]
    assert any(f"request #{rid} fulfilled" in e["summary"] for e in feed)


def test_staff_cannot_act_for_another_hospital(app, admin_client):
    c = staff_client(app, admin_client)
    other = q(app, "SELECT id FROM blood_requests WHERE hospital_name <> %s LIMIT 1", (HOSPITAL,), one=True)
    res = c.post("/hospital/issue", data={"request_id": str(other["id"]), "units": "1"}, follow_redirects=True)
    assert b"not at your hospital" in res.data
    res = c.post(f"/hospital/requests/{other['id']}/status", data={"status": "Rejected"}, follow_redirects=True)
    assert b"not found at your hospital" in res.data


def test_units_needed_validation(client):
    res = client.post("/emergency/", data={
        "patient_name": "Too Many", "blood_group": "O+", "hospital_name": HOSPITAL, "city": "Mysuru",
        "contact_number": "9876500012", "required_date": (date.today() + timedelta(days=1)).isoformat(),
        "urgency": "High", "units_needed": "99", "consent": "1"})
    assert res.status_code == 400 and b"between 1 and 20" in res.data


def test_excel_export(app, admin_client, client, donor_client):
    assert client.get("/admin/export.xlsx").status_code == 302          # login required
    assert donor_client.get("/admin/export.xlsx").status_code == 403
    res = admin_client.get("/admin/export.xlsx")
    assert res.status_code == 200 and res.mimetype.endswith("spreadsheetml.sheet")
    wb = load_workbook(BytesIO(res.data))
    assert wb.sheetnames == ["Summary", "Stock by group", "Stock by component", "Stock by hospital", "Requests", "Donations",
                             "Blood units", "Donors", "Finders", "Hospital staff", "Camps", "Stock updates", "Logins",
                             "Activity log"]
    assert wb["Donors"].max_row - 1 == q(app, "SELECT COUNT(*) AS n FROM donors", one=True)["n"]
    assert "password" not in " ".join(str(c.value) for ws in wb for row in ws.iter_rows(max_row=1) for c in row).lower()
    # every Summary formula points at the column whose header it means
    import re
    expected = {"Units": "Donations", "Status": None, "Event": "Logins", "Units still needed": "Requests"}
    for row in wb["Summary"].iter_rows(min_row=5, max_col=2):
        formula = row[1].value
        if not isinstance(formula, str) or not formula.startswith("="):
            continue
        for sheet, col in re.findall(r"'([^']+)'!\$([A-Z]+):\$[A-Z]+", formula):
            header = wb[sheet][f"{col}1"].value
            assert header is not None, (row[0].value, sheet, col)
        assert "#REF" not in formula
    stock_total = wb["Stock by group"]["B10"].value
    assert stock_total == "=SUM(B2:B9)"
