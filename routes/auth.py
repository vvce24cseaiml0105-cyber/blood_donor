"""Registration (donors and donor finders), login and logout."""
import pymysql
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import audit
import database as db
from auth_utils import login_user, logout_user, safe_next
from validators import normalize_email, validate_donor_form, validate_finder_form

auth_bp = Blueprint("auth", __name__)

# Pre-computed hash so a login for an unknown email costs the same time as a
# real one (avoids revealing which emails are registered via timing).
_DUMMY_HASH = generate_password_hash("dummy-password-for-timing")


def _home_for(user):
    return {"admin": url_for("admin.dashboard"), "finder": url_for("finder.dashboard"),
            "hospital": url_for("hospital.dashboard")}.get(
        user["role"], url_for("donor.dashboard"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(_home_for(g.user))

    form, errors = {}, {}
    if request.method == "POST":
        form = request.form
        data, errors = validate_donor_form(form)

        if not errors and db.query("SELECT 1 FROM users WHERE email = %s", (data["email"],), one=True):
            errors["email"] = "An account with this email already exists. Try logging in."

        if not errors:
            try:
                with db.transaction() as cur:
                    cur.execute(
                        "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'donor')",
                        (data["email"], generate_password_hash(data["password"])),
                    )
                    cur.execute(
                        """INSERT INTO donors (user_id, full_name, age, gender, blood_group, phone,
                                               city, availability, share_contact)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        (cur.lastrowid, data["full_name"], data["age"], data["gender"],
                         data["blood_group"], data["phone"], data["city"],
                         data["availability"], data["share_contact"]),
                    )
            except pymysql.err.IntegrityError:
                # Race condition: same email registered between the check and the insert
                errors["email"] = "An account with this email already exists. Try logging in."
            else:
                new = db.query("""SELECT u.id AS user_id, d.id AS donor_id FROM users u
                                  JOIN donors d ON d.user_id = u.id WHERE u.email = %s""",
                               (data["email"],), one=True)
                audit.log_event(
                    "donor.registered",
                    f"New {data['blood_group']} donor {audit.donor_code(new['donor_id'])} registered in {data['city']}",
                    public=True, subject=f"donor:{new['donor_id']}",
                    actor={"id": new["user_id"], "role": "donor"},
                )
                flash("Registration successful! Thank you for becoming a donor. Please log in.", "success")
                return redirect(url_for("auth.login", registered=1, email=data["email"]))

        flash("Please correct the highlighted fields.", "error")

    return render_template("register.html", form=form, errors=errors), (400 if errors else 200)


@auth_bp.route("/register/finder", methods=["GET", "POST"])
def register_finder():
    """Account for someone looking for blood: sees consenting donors' contacts, tracks requests."""
    if g.user:
        return redirect(_home_for(g.user))
    form, errors = {}, {}
    if request.method == "POST":
        form = request.form
        data, errors = validate_finder_form(form)
        if not errors and db.query("SELECT 1 FROM users WHERE email = %s", (data["email"],), one=True):
            errors["email"] = "An account with this email already exists. Try logging in."
        if not errors:
            try:
                with db.transaction() as cur:
                    cur.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'finder')",
                                (data["email"], generate_password_hash(data["password"])))
                    user_id = cur.lastrowid
                    cur.execute("INSERT INTO finders (user_id, full_name, phone, city) VALUES (%s, %s, %s, %s)",
                                (user_id, data["full_name"], data["phone"], data["city"]))
            except pymysql.err.IntegrityError:
                errors["email"] = "An account with this email already exists. Try logging in."
            else:
                audit.log_event("finder.registered", f"New donor-finder account registered in {data['city']}",
                                actor={"id": user_id, "role": "finder"}, subject=f"user:{user_id}")
                flash("Account created. Log in to see donor contact details and track your requests.", "success")
                return redirect(url_for("auth.login", registered=1, email=data["email"]))
        flash("Please correct the highlighted fields.", "error")
    return render_template("register_finder.html", form=form, errors=errors), (400 if errors else 200)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(_home_for(g.user))

    error = None
    email = normalize_email(request.args.get("email", ""))
    if request.method == "POST":
        email = normalize_email(request.form.get("email"))
        password = request.form.get("password") or ""
        if not email or not password:
            error = "Enter your email and password."
        else:
            user = db.query(
                "SELECT id, email, password_hash, role, is_active FROM users WHERE email = %s",
                (email,), one=True,
            )
            valid = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
            if not user or not valid:
                error = "Invalid email or password."
                audit.record_login("failed_login", user=user, email=email)  # user is None for unknown emails
            elif not user["is_active"]:
                error = "This account has been deactivated. Please contact the administrator."
            else:
                login_user(user)
                db.execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (user["id"],))
                audit.log_event("auth.login", f"Logged in ({user['role']})", actor=user)
                audit.record_login("login", user=user)
                flash("Welcome back! You are now logged in.", "success")
                return redirect(safe_next(request.args.get("next")) or _home_for(user))

    status = 401 if error and request.method == "POST" else 200
    return render_template("login.html", error=error, email=email), status


@auth_bp.route("/owner", methods=["GET", "POST"])
def owner_login():
    """Dedicated login for the owner account (top-level admin). Other accounts are refused here."""
    error, email = None, ""
    if request.method == "POST" and not g.user:
        email = normalize_email(request.form.get("email"))
        password = request.form.get("password") or ""
        user = db.query(
            """SELECT u.id, u.email, u.password_hash, u.role, u.is_active, COALESCE(a.is_owner, 0) AS is_owner
               FROM users u LEFT JOIN admin a ON a.user_id = u.id WHERE u.email = %s""", (email,), one=True)
        valid = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
        if not user or not valid:
            error = "Invalid email or password."
            audit.record_login("failed_login", user=user, email=email)
        elif not user["is_owner"]:
            error = "This is not the owner account. Use the normal login."
            audit.record_login("failed_login", user=user, email=email)
        elif not user["is_active"]:
            error = "This account has been deactivated."
        else:
            login_user(user)
            db.execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (user["id"],))
            audit.log_event("auth.login", "Owner logged in", actor=user)
            audit.record_login("login", user=user)
            flash("Welcome, owner. The data log is under the grid icon in the menu.", "success")
            return redirect(url_for("admin.datalog"))
    return render_template("owner_login.html", error=error, email=email), (401 if error else 200)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    if g.user:
        audit.log_event("auth.logout", "Logged out")
        audit.record_login("logout", user=g.user)
    logout_user()
    flash("You have been logged out securely.", "success")
    return redirect(url_for("main.index"))
