"""Blood-centre directory (category, contacts, stock, camps) and donation camps."""
from datetime import date, timedelta

import database as db
from conftest import login

KR = "K.R. Hospital (Mysore Medical College)"


def q(app, sql, params=(), one=False):
    with app.app_context():
        return db.query(sql, params, one=one)


def test_directory_lists_centres_with_contacts_and_actions(client):
    res = client.get("/directory")
    html = res.data.decode()
    assert res.status_code == 200 and "Nearest blood centres" in html
    assert "K. R. Hospital Blood Centre" in html and "9845817254" in html and "msr.krhospital.bb@gmail.com" in html
    assert "Rotary Mysore Chandrakala Hospital Blood Centre" in html and "9731134312" in html
    assert html.count('data-toggle="stock-') == html.count('data-toggle="camps-') >= 11
    assert "Govt." in html and "Private" in html and "Not listed" in html


def test_directory_shows_stock_per_centre(app, admin_client, client):
    admin_client.post("/admin/stock/add", data={"blood_group": "A+", "component": "Platelets", "hospital_name": KR,
                                                "units": "3", "collected_on": date.today().isoformat()})
    html = client.get("/directory").data.decode()
    kr = html[html.index('id="stock-'):]   # first detail panel onwards
    assert "Platelets" in html and "Stock at K. R. Hospital Blood Centre" in html


def test_admin_publishes_camp_and_donor_registers(app, admin_client, donor_client):
    day = (date.today() + timedelta(days=5)).isoformat()
    res = admin_client.post("/camps/new", data={
        "title": "Test Donation Camp", "organiser": KR, "venue": "Town Hall", "town": "Mysuru",
        "camp_date": day, "start_time": "09:00", "end_time": "13:00", "contact": "9845817254"},
        follow_redirects=True)
    assert b"Camp published" in res.data
    camp = q(app, "SELECT * FROM donation_camps WHERE title = 'Test Donation Camp'", one=True)
    donor_client.post(f"/camps/{camp['id']}/register")
    assert q(app, "SELECT COUNT(*) AS n FROM camp_registrations WHERE camp_id = %s", (camp["id"],), one=True)["n"] == 1
    page = donor_client.get("/camps/").data.decode()
    assert "Test Donation Camp" in page and "Registered" in page
    donor_client.post(f"/camps/{camp['id']}/register", data={"action": "cancel"})
    assert q(app, "SELECT COUNT(*) AS n FROM camp_registrations WHERE camp_id = %s", (camp["id"],), one=True)["n"] == 0
    # the directory shows the camp under its organiser
    assert "Test Donation Camp" in admin_client.get("/directory").data.decode()


def test_camp_validation_and_permissions(app, client, donor_client, admin_client):
    data = {"title": "Bad", "organiser": KR, "venue": "X", "town": "Bengaluru",
            "camp_date": (date.today() - timedelta(days=1)).isoformat(), "start_time": "10:00", "end_time": "09:00"}
    assert client.post("/camps/new", data=data).status_code == 302          # login required
    assert donor_client.post("/camps/new", data=data).status_code == 403    # donors cannot publish
    res = admin_client.post("/camps/new", data=data, follow_redirects=True)
    assert b"cannot be in the past" in res.data and b"Mysuru district" in res.data


def test_hospital_staff_camp_is_for_own_hospital(app, admin_client):
    admin_client.post("/admin/hospitals/staff", data={"hospital_name": "Apollo BGS Hospitals", "staff_name": "Ravi",
                                                      "phone": "9845011111", "email": "camp.staff@example.com",
                                                      "password": "Hospital123"})
    c = app.test_client()
    login(c, "camp.staff@example.com", "Hospital123")
    c.post("/camps/new", data={"title": "Apollo Camp", "organiser": KR, "venue": "Apollo BGS lobby", "town": "Mysuru",
                               "camp_date": (date.today() + timedelta(days=2)).isoformat(),
                               "start_time": "09:00", "end_time": "12:00"})
    assert q(app, "SELECT organiser FROM donation_camps WHERE title = 'Apollo Camp'", one=True)["organiser"] \
        == "Apollo BGS Hospitals"
