"""Admin dashboard - analytics, donor/user management, emergency request review.
Every route is protected by @admin_required (role-based access control)."""
import math

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, send_file, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import audit
import database as db
import donation_review
import karnataka
import stock
from auth_utils import admin_required, owner_required
from validators import (AVAILABILITY, BLOOD_GROUPS, EMAIL_RE, NAME_RE, PHONE_RE, REQUEST_STATUSES, clean,
                        normalize_city, normalize_email, normalize_phone, validate_donation_date,
                        validate_donor_form, validate_password)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

TABS = ("overview", "donors", "users", "requests", "donations", "stock", "hospitals", "logins", "audit", "admins")


def _admin_id():
    row = db.query("SELECT id FROM admin WHERE user_id = %s", (g.user["id"],), one=True)
    return row["id"] if row else None


def _overview():
    totals = db.query(
        """SELECT
             (SELECT COUNT(*) FROM donors)                                        AS donors,
             (SELECT COUNT(*) FROM donors WHERE availability = 'Available')        AS available,
             (SELECT COUNT(DISTINCT city) FROM donors)                            AS cities,
             (SELECT COUNT(*) FROM users)                                         AS users,
             (SELECT COUNT(*) FROM blood_requests WHERE status = 'Unverified')    AS pending_requests,
             (SELECT COUNT(*) FROM donors WHERE created_at >= NOW() - INTERVAL 7 DAY) AS new_this_week""",
        one=True,
    )
    counts = {r["blood_group"]: r["n"] for r in db.query(
        "SELECT blood_group, COUNT(*) AS n FROM donors GROUP BY blood_group")}
    max_count = max(counts.values(), default=0) or 1
    distribution = [
        {"group": bg, "count": counts.get(bg, 0), "pct": round(counts.get(bg, 0) * 100 / max_count)}
        for bg in BLOOD_GROUPS
    ]
    cities = db.query(
        """SELECT city, COUNT(*) AS total, SUM(availability = 'Available') AS available
           FROM donors GROUP BY city ORDER BY total DESC, city LIMIT 10""")
    recent = db.query(
        """SELECT d.id, d.full_name, d.blood_group, d.city, d.availability, d.created_at, d.is_test_data
           FROM donors d ORDER BY d.created_at DESC, d.id DESC LIMIT 8""")
    return {"totals": totals, "distribution": distribution, "cities": cities, "recent": recent}


def _donor_list(args):
    page_size = current_app.config["ADMIN_PAGE_SIZE"]
    f = {
        "q": clean(args.get("q"))[:80],
        "blood_group": clean(args.get("blood_group")).upper(),
        "city": normalize_city(args.get("city"))[:60],
        "availability": clean(args.get("availability")).title(),
    }
    where, params = ["1=1"], []
    if f["q"]:
        like = "%" + f["q"].replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
        where.append("(d.full_name LIKE %s OR u.email LIKE %s OR d.phone LIKE %s)")
        params += [like, like, like]
    if f["blood_group"] in BLOOD_GROUPS:
        where.append("d.blood_group = %s")
        params.append(f["blood_group"])
    else:
        f["blood_group"] = ""
    if f["city"]:
        where.append("d.city LIKE %s")
        params.append(db.like_prefix(f["city"]))
    if f["availability"] in AVAILABILITY:
        where.append("d.availability = %s")
        params.append(f["availability"])
    else:
        f["availability"] = ""

    where_sql = " AND ".join(where)
    total = db.scalar(f"SELECT COUNT(*) FROM donors d JOIN users u ON u.id = d.user_id WHERE {where_sql}", params)
    pages = max(1, math.ceil(total / page_size))
    try:
        page = min(max(1, int(args.get("page", 1))), pages)
    except ValueError:
        page = 1
    rows = db.query(
        f"""SELECT d.*, u.email, u.is_active FROM donors d JOIN users u ON u.id = d.user_id
            WHERE {where_sql} ORDER BY d.created_at DESC, d.id DESC LIMIT %s OFFSET %s""",
        params + [page_size, (page - 1) * page_size],
    )
    return {"rows": rows, "filters": f, "total": total, "page": page, "pages": pages}


@admin_bp.route("/")
@admin_required
def dashboard():
    tab = request.args.get("tab", "overview")
    if tab not in TABS:
        tab = "overview"
    ctx = {"tab": tab, "overview": _overview()}
    if tab == "donors":
        ctx["donor_list"] = _donor_list(request.args)
    elif tab == "users":
        ctx["users"] = db.query(
            """SELECT u.id, u.email, u.role, u.is_active, u.created_at, u.last_login_at,
                      COALESCE(d.full_name, f.full_name, a.full_name, hs.staff_name) AS full_name
               FROM users u LEFT JOIN donors d ON d.user_id = u.id LEFT JOIN admin a ON a.user_id = u.id
               LEFT JOIN finders f ON f.user_id = u.id
               LEFT JOIN hospital_staff hs ON hs.user_id = u.id
               ORDER BY u.role = 'admin' DESC, u.created_at DESC LIMIT 200""")
    elif tab == "requests":
        status = request.args.get("status", "")
        status = status if status in REQUEST_STATUSES else ""
        ctx["status_filter"] = status
        ctx["requests"] = db.query(
            """SELECT r.*, a.full_name AS verified_by_name FROM blood_requests r
               LEFT JOIN admin a ON a.id = r.verified_by
               WHERE (%s = '' OR r.status = %s)
               ORDER BY FIELD(r.status, 'Unverified', 'Verified', 'Fulfilled', 'Rejected'),
                        FIELD(r.urgency, 'Critical', 'High', 'Moderate'), r.required_date LIMIT 200""",
            (status, status))
    elif tab == "donations":
        ctx["donations"] = db.query(
            """SELECT dn.*, d.full_name, d.phone, r.patient_name, r.blood_group AS request_group,
                      a.full_name AS verified_by_name
               FROM donations dn
               LEFT JOIN donors d ON d.id = dn.donor_id
               LEFT JOIN blood_requests r ON r.id = dn.request_id
               LEFT JOIN admin a ON a.id = dn.verified_by
               ORDER BY dn.status = 'Pending' DESC, dn.created_at DESC LIMIT 200""")
    elif tab == "stock":
        ctx["stock_summary"] = stock.summary()
        ctx["matrix"] = stock.matrix()
        ctx["alerts"] = stock.expiry_alerts()
        ctx["stock_hospitals"] = db.query("SELECT * FROM v_blood_stock ORDER BY hospital_name, blood_group")
        ctx["units"] = stock.recent_units()
        ctx["open_requests"] = db.query(
            """SELECT id, patient_name, blood_group, component, hospital_name, urgency FROM blood_requests
               WHERE status IN ('Unverified', 'Verified') ORDER BY FIELD(urgency, 'Critical', 'High', 'Moderate'), id""")
        ctx["mysuru_hospitals"] = karnataka.hospital_names()
        ctx["shelf_days"] = stock.SHELF_LIFE_DAYS
        ctx["today"] = stock.today()
    elif tab == "hospitals":
        ctx["mysuru_hospitals"] = karnataka.hospital_names()
        ctx["staff"] = db.query(
            """SELECT s.*, u.email, u.is_active, u.last_login_at FROM hospital_staff s
               JOIN users u ON u.id = s.user_id ORDER BY s.hospital_name, s.staff_name""")
        ctx["checkins"] = stock.last_checkins()
        ctx["levels"] = {h: sum(stock.hospital_levels(h).values()) for h in ctx["mysuru_hospitals"]}
    elif tab == "admins":
        ctx["admins"] = db.query(
            """SELECT u.id, u.email, u.is_active, u.created_at, u.last_login_at, a.full_name, a.is_owner
               FROM users u JOIN admin a ON a.user_id = u.id WHERE u.role = 'admin'
               ORDER BY a.is_owner DESC, u.created_at""")
    elif tab == "logins":
        ctx["logins"] = audit.login_history(limit=300)
    elif tab == "audit":
        ctx["activity"] = audit.all_activity()
        ctx["chain"] = audit.verify_chain()
    return render_template("admin.html", **ctx)


@admin_bp.route("/donations/<int:donation_id>/<action>", methods=["POST"])
@admin_required
def review_donation(donation_id, action):
    """Verify or reject a donor-recorded donation (the admin acts for the hospital / blood bank)."""
    if action not in ("verify", "reject"):
        abort(404)
    ok, msg = donation_review.review(donation_id, action, reviewer_user=g.user["id"],
                                     reviewer_name="an administrator", admin_id=_admin_id())
    if not ok and msg == "Donation not found.":
        abort(404)
    flash(msg, "success" if ok else "info")
    return redirect(url_for("admin.dashboard", tab="donations"))


@admin_bp.route("/hospitals/staff", methods=["POST"])
@admin_required
def create_hospital_staff():
    """Create a login for a hospital's blood-bank staff (they keep its stock up to date)."""
    back = redirect(url_for("admin.dashboard", tab="hospitals"))
    hospital = " ".join(clean(request.form.get("hospital_name")).split())
    name = " ".join(clean(request.form.get("staff_name")).split())
    phone = normalize_phone(request.form.get("phone"))
    email = normalize_email(request.form.get("email"))
    password = request.form.get("password") or ""
    errors = []
    if hospital not in karnataka.hospital_names():
        errors.append("Choose a Mysuru hospital.")
    if not NAME_RE.match(name):
        errors.append("Enter the staff member's name.")
    if not PHONE_RE.match(phone):
        errors.append("Enter a valid phone number.")
    if not EMAIL_RE.match(email):
        errors.append("Enter a valid email.")
    errors.extend(validate_password(password).values())
    if not errors and db.query("SELECT 1 FROM users WHERE email = %s", (email,), one=True):
        errors.append("An account with this email already exists.")
    if errors:
        flash(" ".join(errors), "error")
        return back
    with db.transaction() as cur:
        cur.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'hospital')",
                    (email, generate_password_hash(password)))
        user_id = cur.lastrowid
        cur.execute("INSERT INTO hospital_staff (user_id, hospital_name, staff_name, phone) VALUES (%s, %s, %s, %s)",
                    (user_id, hospital, name, phone))
    audit.log_event("admin.hospital_staff_created", f"Created blood-bank login for {hospital} ({email})",
                    subject=f"user:{user_id}")
    flash(f"Login created for {name} at {hospital}. Share the email and password with them securely.", "success")
    return back


@admin_bp.route("/datalog")
@admin_required
def datalog():
    """Open the full data log in the browser - the same sheets as the Excel export."""
    import export_xlsx as xl
    sheets = xl._sheets()
    names = [name for name, _, _ in sheets]
    current = request.args.get("sheet", "Activity log")
    if current not in names:
        current = names[0]
    headers, rows = next((h, r) for n, h, r in sheets if n == current)
    audit.log_event("admin.datalog_viewed", f"Opened the data log ({current})")
    return render_template("admin_datalog.html", names=names, current=current, headers=headers, rows=rows,
                           counts={n: len(r) for n, _, r in sheets})


@admin_bp.route("/datalog.xlsx")
@admin_required
def datalog_xlsx():
    """One sheet of the data log as a formatted Excel file (opens directly in Excel)."""
    import export_xlsx as xl
    result = xl.build_single_sheet(request.args.get("sheet", ""))
    if not result:
        abort(404)
    data, name = result
    audit.log_event("admin.export", f"Downloaded data-log sheet '{request.args.get('sheet')}' as Excel")
    return send_file(data, as_attachment=True, download_name=name,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@admin_bp.route("/datalog.csv")
@admin_required
def datalog_csv():
    """One sheet of the data log as CSV (opens in Excel)."""
    import csv
    import io

    import export_xlsx as xl
    sheets = {n: (h, r) for n, h, r in xl._sheets()}
    name = request.args.get("sheet", "")
    if name not in sheets:
        abort(404)
    headers, rows = sheets[name]
    out = io.StringIO()
    out.write("\ufeff")   # BOM so Excel reads UTF-8 (₹, →, names) correctly
    writer = csv.writer(out)
    writer.writerow(headers)
    writer.writerows(rows)
    audit.log_event("admin.export", f"Downloaded data-log sheet '{name}' as CSV")
    filename = name.lower().replace(" ", "_") + ".csv"
    return current_app.response_class(out.getvalue(), mimetype="text/csv",
                                      headers={"Content-Disposition": f"attachment; filename={filename}"})


@admin_bp.route("/admins", methods=["POST"])
@owner_required
def create_admin():
    """Create another administrator account."""
    name = " ".join(clean(request.form.get("full_name")).split())
    email = normalize_email(request.form.get("email"))
    password = request.form.get("password") or ""
    errors = []
    if not NAME_RE.match(name):
        errors.append("Enter the admin's full name.")
    if not EMAIL_RE.match(email):
        errors.append("Enter a valid email.")
    errors.extend(validate_password(password, request.form.get("confirm_password") or "").values())
    if not errors and db.query("SELECT 1 FROM users WHERE email = %s", (email,), one=True):
        errors.append("An account with this email already exists.")
    if errors:
        flash(" ".join(errors), "error")
    else:
        with db.transaction() as cur:
            user_id = db.create_admin(cur, email, password, name)
        audit.log_event("admin.admin_created", f"Created administrator account {email}", subject=f"user:{user_id}")
        flash(f"Administrator {name} ({email}) created.", "success")
    return redirect(url_for("admin.dashboard", tab="admins"))


@admin_bp.route("/admins/<int:user_id>/<action>", methods=["POST"])
@owner_required
def manage_admin(user_id, action):
    """Owner only: disable, enable or remove another administrator."""
    if action not in ("disable", "enable", "remove"):
        abort(404)
    target = db.query("""SELECT u.id, u.email, a.is_owner FROM users u JOIN admin a ON a.user_id = u.id
                         WHERE u.id = %s AND u.role = 'admin'""", (user_id,), one=True)
    if not target:
        abort(404)
    if target["id"] == g.user["id"] or target["is_owner"]:
        flash("The owner account cannot be disabled or removed here.", "error")
        return redirect(url_for("admin.dashboard", tab="admins"))
    if action == "remove":
        db.execute("DELETE FROM users WHERE id = %s", (user_id,))
    else:
        db.execute("UPDATE users SET is_active = %s WHERE id = %s", (1 if action == "enable" else 0, user_id))
    audit.log_event(f"owner.admin_{action}", f"Owner {action}d administrator {target['email']}", subject=f"user:{user_id}")
    flash(f"Administrator {target['email']} {action}d.", "success")
    return redirect(url_for("admin.dashboard", tab="admins"))


@admin_bp.route("/password", methods=["POST"])
@admin_required
def change_password():
    user = db.query("SELECT password_hash FROM users WHERE id = %s", (g.user["id"],), one=True)
    if not check_password_hash(user["password_hash"], request.form.get("current_password") or ""):
        flash("Current password is incorrect.", "error")
        return redirect(url_for("admin.dashboard", tab="admins"))
    errors = validate_password(request.form.get("password") or "", request.form.get("confirm_password") or "")
    if errors:
        flash(next(iter(errors.values())), "error")
        return redirect(url_for("admin.dashboard", tab="admins"))
    db.execute("UPDATE users SET password_hash = %s WHERE id = %s",
               (generate_password_hash(request.form["password"]), g.user["id"]))
    audit.log_event("admin.password_changed", "Changed own password")
    flash("Your password has been changed.", "success")
    return redirect(url_for("admin.dashboard", tab="admins"))


@admin_bp.route("/export.xlsx")
@admin_required
def export_xlsx():
    """Download every log (donors, requests, donations, units, stock, logins, audit) as Excel."""
    import export_xlsx as xl
    audit.log_event("admin.export", "Downloaded the Excel export of the database")
    return send_file(xl.build_workbook(), as_attachment=True, download_name=xl.filename(),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@admin_bp.route("/stock/add", methods=["POST"])
@admin_required
def add_stock():
    """Enter units a hospital / blood bank already holds (e.g. from a donation camp)."""
    back = redirect(url_for("admin.dashboard", tab="stock"))
    bg = clean(request.form.get("blood_group")).upper()
    component = clean(request.form.get("component")) or stock.DEFAULT_COMPONENT
    hospital = " ".join(clean(request.form.get("hospital_name")).split())
    count = clean(request.form.get("units"))
    collected, error = validate_donation_date(request.form.get("collected_on"))
    if bg not in BLOOD_GROUPS:
        error = "Choose a blood group."
    elif component not in stock.COMPONENTS:
        error = "Choose a blood component."
    elif hospital not in karnataka.hospital_names():
        error = "Choose a Mysuru hospital from the list."
    elif not count.isdigit() or not 1 <= int(count) <= stock.MAX_UNITS_PER_ENTRY:
        error = f"Units must be a number from 1 to {stock.MAX_UNITS_PER_ENTRY}."
    if error:
        flash(error, "error")
        return back
    with db.transaction() as cur:
        expires = stock.add_units(cur, bg, hospital, int(count), collected, "Stock entry", component=component)
    audit.log_event("stock.added",
                    f"{count} unit(s) of {bg} {component} added to stock at {hospital} (expire {expires:%d %b %Y})",
                    public=True, subject="stock")
    flash(f"{count} unit(s) of {bg} {component} added at {hospital}. They expire on {expires:%d %b %Y}.", "success")
    return back


@admin_bp.route("/stock/issue", methods=["POST"])
@admin_required
def issue_stock():
    """Issue units to an emergency request (nearest expiry first, same hospital preferred)."""
    rid, count = clean(request.form.get("request_id")), clean(request.form.get("units"))
    if not rid.isdigit() or not count.isdigit() or not 1 <= int(count) <= stock.MAX_UNITS_PER_ENTRY:
        flash("Choose a request and a number of units.", "error")
        return redirect(url_for("admin.dashboard", tab="stock"))
    issued, error, req = stock.issue_to_request(int(rid), int(count))
    if error:
        flash(error, "error")
    else:
        audit.log_event("stock.issued",
                        f"{issued} unit(s) of {req['blood_group']} issued to emergency request #{req['id']} "
                        f"at {req['hospital_name']}", public=True, subject=f"request:{req['id']}")
        msg = f"{issued} unit(s) issued to request #{req['id']}."
        if donation_review.check_fulfilment(req["id"], by="an administrator"):
            msg += " It now has all the units it needs and is marked Fulfilled."
        flash(msg, "success")
    return redirect(url_for("admin.dashboard", tab="stock"))


@admin_bp.route("/stock/discard-expired", methods=["POST"])
@admin_required
def discard_expired_stock():
    n = stock.discard_expired()
    if n:
        audit.log_event("stock.discarded", f"{n} expired unit(s) removed from stock", public=True, subject="stock")
    flash(f"{n} expired unit(s) discarded." if n else "No expired units to discard.", "success")
    return redirect(url_for("admin.dashboard", tab="stock"))


@admin_bp.route("/donors/<int:donor_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_donor(donor_id):
    donor = db.query(
        "SELECT d.*, u.email, u.is_active FROM donors d JOIN users u ON u.id = d.user_id WHERE d.id = %s",
        (donor_id,), one=True)
    if donor is None:
        abort(404)
    errors, form = {}, donor
    if request.method == "POST":
        form = request.form
        data, errors = validate_donor_form(form, require_password=False)
        if not errors and db.query("SELECT 1 FROM users WHERE email = %s AND id <> %s",
                                   (data["email"], donor["user_id"]), one=True):
            errors["email"] = "Another account already uses this email."
        if not errors:
            with db.transaction() as cur:
                cur.execute("UPDATE users SET email = %s WHERE id = %s", (data["email"], donor["user_id"]))
                cur.execute(
                    """UPDATE donors SET full_name=%s, age=%s, gender=%s, blood_group=%s, phone=%s,
                                         city=%s, availability=%s, share_contact=%s WHERE id=%s""",
                    (data["full_name"], data["age"], data["gender"], data["blood_group"], data["phone"],
                     data["city"], data["availability"], data["share_contact"], donor_id))
            audit.log_event("admin.donor_edited", f"Edited donor record {audit.donor_code(donor_id)}",
                            subject=f"donor:{donor_id}")
            flash(f"Donor record for {data['full_name']} updated.", "success")
            return redirect(url_for("admin.dashboard", tab="donors"))
        flash("Please correct the highlighted fields.", "error")
    return render_template("admin_edit.html", donor=donor, form=form, errors=errors), (400 if errors else 200)


@admin_bp.route("/donors/<int:donor_id>/delete", methods=["POST"])
@admin_required
def delete_donor(donor_id):
    donor = db.query("SELECT user_id, full_name FROM donors WHERE id = %s", (donor_id,), one=True)
    if donor is None:
        abort(404)
    db.execute("DELETE FROM users WHERE id = %s AND role = 'donor'", (donor["user_id"],))
    audit.log_event("admin.donor_deleted", f"Deleted donor record {audit.donor_code(donor_id)} and its account",
                    subject=f"donor:{donor_id}")
    flash(f"Donor record '{donor['full_name']}' and its account were deleted.", "success")
    return redirect(url_for("admin.dashboard", tab="donors"))


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle_user(user_id):
    if user_id == g.user["id"]:
        flash("You cannot deactivate your own admin account.", "error")
        return redirect(url_for("admin.dashboard", tab="users"))
    target = db.query("""SELECT u.role, COALESCE(a.is_owner, 0) AS is_owner FROM users u
                         LEFT JOIN admin a ON a.user_id = u.id WHERE u.id = %s""", (user_id,), one=True)
    if target and target["is_owner"]:
        flash("The owner account cannot be deactivated.", "error")
        return redirect(url_for("admin.dashboard", tab="users"))
    if target and target["role"] == "admin" and not g.user.get("is_owner"):
        flash("Only the owner can deactivate administrators.", "error")
        return redirect(url_for("admin.dashboard", tab="users"))
    _, changed = db.execute("UPDATE users SET is_active = 1 - is_active WHERE id = %s", (user_id,))
    if not changed:
        abort(404)
    audit.log_event("admin.user_toggled", f"Changed active status of user #{user_id}", subject=f"user:{user_id}")
    flash("User account status updated.", "success")
    return redirect(url_for("admin.dashboard", tab="users"))


@admin_bp.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete_user(user_id):
    if user_id == g.user["id"]:
        flash("You cannot delete your own admin account.", "error")
        return redirect(url_for("admin.dashboard", tab="users"))
    _, changed = db.execute("DELETE FROM users WHERE id = %s AND role IN ('donor', 'finder', 'hospital')", (user_id,))
    if changed:
        audit.log_event("admin.user_deleted", f"Deleted user account #{user_id}", subject=f"user:{user_id}")
    flash("User account deleted." if changed else "Only donor, finder and hospital accounts can be deleted here.",
          "success" if changed else "error")
    return redirect(url_for("admin.dashboard", tab="users"))


@admin_bp.route("/requests/<int:request_id>/status", methods=["POST"])
@admin_required
def update_request_status(request_id):
    status = request.form.get("status")
    if status not in REQUEST_STATUSES:
        abort(400)
    if not db.query("SELECT 1 FROM blood_requests WHERE id = %s", (request_id,), one=True):
        abort(404)
    db.execute(
        """UPDATE blood_requests SET status = %s,
               verified_by = IF(%s = 'Unverified', NULL, %s),
               verified_at = IF(%s = 'Unverified', NULL, NOW())
           WHERE id = %s""",
        (status, status, _admin_id(), status, request_id))
    audit.log_event("request.status", f"Emergency request #{request_id} marked {status} by an administrator",
                    public=True, subject=f"request:{request_id}")
    flash(f"Request #{request_id} marked as {status}.", "success")
    return redirect(url_for("admin.dashboard", tab="requests"))


@admin_bp.route("/requests/<int:request_id>/delete", methods=["POST"])
@admin_required
def delete_request(request_id):
    _, changed = db.execute("DELETE FROM blood_requests WHERE id = %s", (request_id,))
    if not changed:
        abort(404)
    audit.log_event("admin.request_deleted", f"Deleted emergency request #{request_id}",
                    subject=f"request:{request_id}")
    flash(f"Request #{request_id} deleted.", "success")
    return redirect(url_for("admin.dashboard", tab="requests"))
