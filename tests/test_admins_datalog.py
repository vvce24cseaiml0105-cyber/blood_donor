"""Admin accounts and the in-browser data log."""
import database as db
from conftest import login


def q(app, sql, params=(), one=False):
    with app.app_context():
        return db.query(sql, params, one=one)


def test_admin_opens_data_log_and_every_sheet(admin_client):
    res = admin_client.get("/admin/datalog")
    assert res.status_code == 200 and b"Data log" in res.data and b"Open everything in Excel" in res.data
    for sheet in ("Donors", "Requests", "Donations", "Blood units", "Logins", "Activity log", "Camps"):
        page = admin_client.get(f"/admin/datalog?sheet={sheet}")
        assert page.status_code == 200 and sheet.encode() in page.data
    assert b"<td>" in admin_client.get("/admin/datalog?sheet=Donors").data


def test_data_log_csv_download(admin_client):
    res = admin_client.get("/admin/datalog.csv?sheet=Donors")
    assert res.status_code == 200 and res.mimetype == "text/csv"
    text = res.data.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("Donor ID,Name,Blood group")
    assert admin_client.get("/admin/datalog.csv?sheet=Nope").status_code == 404


def test_only_admins_can_open_data_log(client, donor_client):
    assert client.get("/admin/datalog").status_code == 302
    assert donor_client.get("/admin/datalog").status_code == 403
    assert donor_client.get("/admin/datalog.csv?sheet=Donors").status_code == 403


def owner_client(app):
    with app.app_context():
        if not db.query("SELECT 1 FROM users WHERE email = 'owner@example.com'", one=True):
            with db.transaction() as cur:
                db.create_admin(cur, "owner@example.com", "Owner1234", "Project Owner", is_owner=True)
    c = app.test_client()
    login(c, "owner@example.com", "Owner1234")
    return c


def test_admin_creates_admin_who_can_log_in(app, admin_client):
    admin_client = owner_client(app)          # only the owner can create admins
    res = admin_client.post("/admin/admins", data={"full_name": "Second Admin", "email": "second.admin@example.com",
                                                   "password": "Second123", "confirm_password": "Second123"},
                            follow_redirects=True)
    assert b"Administrator Second Admin" in res.data
    c = app.test_client()
    assert login(c, "second.admin@example.com", "Second123").headers["Location"].endswith("/admin/")
    assert c.get("/admin/datalog").status_code == 200
    # change own password
    c.post("/admin/password", data={"current_password": "Second123", "password": "Changed123",
                                    "confirm_password": "Changed123"})
    c2 = app.test_client()
    assert login(c2, "second.admin@example.com", "Changed123").headers["Location"].endswith("/admin/")


def test_viewing_data_log_is_audited(app, admin_client):
    admin_client.get("/admin/datalog?sheet=Logins")
    row = q(app, "SELECT summary FROM activity_log WHERE event_type = 'admin.datalog_viewed' ORDER BY id DESC LIMIT 1",
            one=True)
    assert row and "Logins" in row["summary"]


def test_owner_powers(app, admin_client):
    owner = owner_client(app)
    page = owner.get("/admin/?tab=admins").data.decode()
    assert "Owner</span>" in page and "Create admin" in page
    assert owner.get("/admin/datalog").status_code == 200
    # a normal admin cannot create, disable or remove admins
    res = admin_client.post("/admin/admins", data={"full_name": "Sneaky Admin", "email": "sneaky@example.com",
                                                   "password": "Sneaky123", "confirm_password": "Sneaky123"})
    assert res.status_code == 403
    assert b"Only the <strong>owner</strong>" in admin_client.get("/admin/?tab=admins").data
    owner_id = q(app, "SELECT id FROM users WHERE email = 'owner@example.com'", one=True)["id"]
    assert admin_client.post(f"/admin/admins/{owner_id}/disable").status_code == 403
    res = admin_client.post(f"/admin/users/{owner_id}/toggle", follow_redirects=True)
    assert b"owner account cannot be deactivated" in res.data
    # the owner can disable and re-enable another admin
    admin_id = q(app, "SELECT id FROM users WHERE email = %s", (app.config["ADMIN_EMAIL"],), one=True)["id"]
    owner.post(f"/admin/admins/{admin_id}/disable")
    assert q(app, "SELECT is_active FROM users WHERE id = %s", (admin_id,), one=True)["is_active"] == 0
    owner.post(f"/admin/admins/{admin_id}/enable")
    assert q(app, "SELECT is_active FROM users WHERE id = %s", (admin_id,), one=True)["is_active"] == 1


def test_owner_login_page(app, client, admin_client):
    owner_client(app)  # make sure the owner exists
    page = client.get("/owner")
    assert page.status_code == 200 and b"Owner login" in page.data
    assert b'href="/owner"' in client.get("/").data                       # visible in the menu
    # a normal admin is refused on the owner page
    res = app.test_client().post("/owner", data={"email": app.config["ADMIN_EMAIL"],
                                                 "password": app.config["ADMIN_PASSWORD"]})
    assert res.status_code == 401 and b"not the owner account" in res.data
    # the owner lands on the data log, which opens on all activity
    c = app.test_client()
    res = c.post("/owner", data={"email": "owner@example.com", "password": "Owner1234"})
    assert res.headers["Location"].endswith("/admin/datalog")
    page = c.get("/admin/datalog").data.decode()
    assert "Activity log" in page and 'aria-label="Data log"' in page and "Open everything in Excel" in page


def test_side_rail_and_spreadsheet_view(app, client):
    owner = owner_client(app)
    home = owner.get("/").data.decode()
    assert 'class="side-rail"' in home and "Spreadsheet: all activity" in home and "Download Excel file" in home
    assert 'class="side-rail"' not in client.get("/").data.decode()          # not for the public
    sheet = owner.get("/admin/datalog?sheet=Donors").data.decode()
    assert 'class="sheet-letters"' in sheet and 'class="sheet-tabs"' in sheet and ">A</th>" in sheet


def test_single_sheet_excel_download(admin_client):
    from io import BytesIO
    from openpyxl import load_workbook
    res = admin_client.get("/admin/datalog.xlsx?sheet=Activity log")
    assert res.status_code == 200 and res.mimetype.endswith("spreadsheetml.sheet")
    wb = load_workbook(BytesIO(res.data))
    assert wb.sheetnames == ["Activity log"] and wb.active["A1"].value == "Entry"
    assert admin_client.get("/admin/datalog.xlsx?sheet=Nope").status_code == 404
