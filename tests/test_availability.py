"""Blood components, compatibility, availability search, freshness, unit tracing and expiry alerts."""
from datetime import date, timedelta

import database as db
import stock

KR = "K.R. Hospital (Mysore Medical College)"
JSS = "JSS Hospital"


def q(app, sql, params=(), one=False):
    with app.app_context():
        return db.query(sql, params, one=one)


def add(admin_client, bg, component, hospital, units=1, collected=None):
    return admin_client.post("/admin/stock/add", data={
        "blood_group": bg, "component": component, "hospital_name": hospital, "units": str(units),
        "collected_on": (collected or date.today()).isoformat()}, follow_redirects=True)


def test_component_shelf_life(app, admin_client):
    add(admin_client, "AB+", "Platelets", JSS, 2)
    unit = q(app, """SELECT * FROM blood_units WHERE component = 'Platelets' AND hospital_name = %s
                     ORDER BY id DESC LIMIT 1""", (JSS,), one=True)
    assert unit["expires_on"] == date.today() + timedelta(days=5)
    add(admin_client, "AB+", "Fresh Frozen Plasma", JSS, 1)
    ffp = q(app, "SELECT expires_on FROM blood_units WHERE component = 'Fresh Frozen Plasma' ORDER BY id DESC LIMIT 1",
            one=True)
    assert ffp["expires_on"] == date.today() + timedelta(days=365)


def test_compatibility_rules():
    assert set(stock.compatible_groups("A+", "Packed Red Blood Cells")) == {"A+", "A-", "O+", "O-"}
    assert set(stock.compatible_groups("O-", "Whole Blood")) == {"O-"}
    assert set(stock.compatible_groups("O+", "Fresh Frozen Plasma")) == set(stock.BLOOD_GROUPS)  # any plasma
    assert set(stock.compatible_groups("AB-", "Fresh Frozen Plasma")) == {"AB+", "AB-"}          # AB plasma only
    assert stock.compatible_groups("B+", "Platelets") == ["B+"]


def test_availability_search_filters_and_freshness(app, admin_client, client):
    add(admin_client, "O-", "Packed Red Blood Cells", KR, 4)
    page = client.get("/availability?blood_group=O-&component=Packed+Red+Blood+Cells")
    assert page.status_code == 200
    html = page.data.decode()
    assert KR.replace("&", "&amp;") in html and "Never confirmed by hospital" in html
    kr_row = html[html.index("K.R. Hospital (Mysore Medical College)</strong>"):]
    assert 'class="avail-n">4<' in kr_row[:600]
    # blood-centre contact from the public directory is shown
    assert "9845817254" in html and "msr.krhospital.bb@gmail.com" in html
    # compatible red cells for an A+ patient include O-
    html = client.get("/availability?blood_group=A%2B&component=Packed+Red+Blood+Cells&compatible=1").data.decode()
    assert "O- × 4" in html


def test_trace_a_unit(app, admin_client, client):
    add(admin_client, "B+", "Whole Blood", KR, 1)
    uid = q(app, "SELECT MAX(id) AS id FROM blood_units", one=True)["id"]
    page = client.get(f"/trace?unit=U-{uid:05d}").data.decode()
    assert f"U-{uid:05d}" in page and "Collected" in page and "Waiting for a patient" in page
    assert b"No unit" in client.get("/trace?unit=U-99999").data


def test_expiry_alert_suggests_transfer(app, admin_client, client):
    # 2 units of B- whole blood at JSS expiring in 2 days, and an open B- request at K.R. Hospital
    add(admin_client, "B-", "Whole Blood", JSS, 2, collected=date.today() - timedelta(days=33))
    client.post("/emergency/", data={
        "patient_name": "Transfer Case", "blood_group": "B-", "component": "Whole Blood", "hospital_name": KR,
        "city": "Mysuru", "contact_number": "9876500077", "urgency": "Critical", "units_needed": "2", "consent": "1",
        "required_date": (date.today() + timedelta(days=1)).isoformat()})
    rid = q(app, "SELECT id FROM blood_requests WHERE patient_name = 'Transfer Case'", one=True)["id"]
    with app.app_context():
        alerts = [a for a in stock.expiry_alerts() if a["hospital_name"] == JSS and a["blood_group"] == "B-"]
    assert alerts and alerts[0]["units"] >= 2
    assert any(s["request_id"] == rid for s in alerts[0]["suggestions"])
    assert b"Transfer" in admin_client.get("/admin/?tab=stock").data


def test_request_component_must_match_stock(app, admin_client, client):
    add(admin_client, "AB-", "Whole Blood", KR, 2)
    client.post("/emergency/", data={
        "patient_name": "Plasma Case", "blood_group": "AB-", "component": "Fresh Frozen Plasma", "hospital_name": KR,
        "city": "Mysuru", "contact_number": "9876500078", "urgency": "High", "units_needed": "1", "consent": "1",
        "required_date": (date.today() + timedelta(days=1)).isoformat()})
    rid = q(app, "SELECT id FROM blood_requests WHERE patient_name = 'Plasma Case'", one=True)["id"]
    res = admin_client.post("/admin/stock/issue", data={"request_id": str(rid), "units": "1"}, follow_redirects=True)
    assert b"Fresh Frozen Plasma are in stock - cannot issue" in res.data      # whole blood is not plasma


def test_request_link_prefills_emergency_form(client):
    html = client.get("/emergency/?blood_group=O-&component=Platelets&hospital_name=JSS+Hospital").data.decode()
    assert 'value="O-" selected' in html and "<option selected>Platelets</option>" in html
    assert 'value="JSS Hospital"' in html


def test_geolocation_allowed_for_near_me(client):
    assert "geolocation=(self)" in client.get("/availability").headers["Permissions-Policy"]


def test_demo_data_is_flagged_and_removable(app, client):
    import demo
    with app.app_context():
        result = demo.seed()
        assert result["units"] > 100 and len(result["logins"]) == 4
        assert stock.has_demo_data()
    page = client.get("/availability").data.decode()
    assert "Demonstration data" in page and "Confirmed" in page and "4 days ago" in page
    login_email, login_pw = result["logins"][0][1], result["logins"][0][2]
    c = app.test_client()
    assert c.post("/login", data={"email": login_email, "password": login_pw}).headers["Location"].endswith("/hospital/")
    with app.app_context():
        alerts = stock.expiry_alerts()
        assert any(a["hospital_name"] == "JSS Hospital" and a["blood_group"] == "O-" for a in alerts)
        removed = demo.clear()
        assert removed > 100 and not stock.has_demo_data()
        assert not db.query("SELECT 1 FROM users WHERE email = %s", (login_email,), one=True)
    assert "Demonstration data" not in client.get("/availability").data.decode()
