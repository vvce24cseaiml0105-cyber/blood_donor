"""Donor dashboard: profile, availability, donation log, privacy, password, account."""
from datetime import date

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import audit
import database as db
import karnataka
from auth_utils import donor_required, logout_user
from validators import (AVAILABILITY, COMPATIBLE_DONORS, DONATION_GAP_DAYS, DONATION_UNIT_CHOICES, HOSPITAL_RE, clean,
                        next_eligible_date, validate_donation_date, validate_donor_form, validate_password)

donor_bp = Blueprint("donor", __name__, url_prefix="/dashboard")


def _current_donor():
    return db.query(
        """SELECT d.*, u.email, u.created_at AS member_since, u.last_login_at
           FROM donors d JOIN users u ON u.id = d.user_id WHERE d.user_id = %s""",
        (g.user["id"],), one=True,
    )


def _recipient_groups(donor_group):
    """Blood groups this donor can give to (general red-cell reference)."""
    return [r for r, donors in COMPATIBLE_DONORS.items() if donor_group in donors]


def _requests_donor_can_help(donor):
    groups = _recipient_groups(donor["blood_group"])
    return db.query(
        """SELECT r.id, r.patient_name, r.blood_group, r.hospital_name, r.city, r.required_date, r.urgency,
                  r.status, r.units_needed, v.units_received
           FROM blood_requests r JOIN v_request_units v ON v.request_id = r.id
           WHERE r.status IN ('Unverified', 'Verified') AND r.required_date >= CURDATE() - INTERVAL 7 DAY
             AND r.blood_group IN (""" + ", ".join(["%s"] * len(groups)) + """)
           ORDER BY FIELD(r.urgency, 'Critical', 'High', 'Moderate'), r.required_date LIMIT 30""",
        groups,
    )


def _render_dashboard(donor, errors=None, form=None, tab="overview", status=200):
    eligible_on = next_eligible_date(donor["last_donation_date"])
    open_requests = db.query(
        """SELECT id, patient_name, blood_group, hospital_name, city, required_date, urgency, status
           FROM blood_requests
           WHERE status IN ('Unverified', 'Verified') AND required_date >= CURDATE()
             AND blood_group = %s
           ORDER BY FIELD(urgency, 'Critical', 'High', 'Moderate'), required_date LIMIT 5""",
        (donor["blood_group"],),
    )
    extra = {"units": db.query("SELECT * FROM v_donor_units WHERE donor_id = %s", (donor["id"],), one=True)}
    if tab == "donations":
        extra["donations"] = db.query(
            """SELECT dn.*, r.patient_name, r.blood_group AS request_group
               FROM donations dn LEFT JOIN blood_requests r ON r.id = dn.request_id
               WHERE dn.donor_id = %s ORDER BY dn.donation_date DESC, dn.id DESC""",
            (donor["id"],))
        extra["helpable_requests"] = _requests_donor_can_help(donor)
        extra["activity"] = audit.user_activity(g.user["id"])
        extra["mysuru_hospitals"] = karnataka.hospital_names()
    return render_template(
        "dashboard.html", donor=donor, errors=errors or {}, form=form or donor, tab=tab,
        eligible_on=eligible_on, today=date.today(), gap_days=DONATION_GAP_DAYS,
        open_requests=open_requests, donor_code=audit.donor_code(donor["id"]), **extra,
    ), status


@donor_bp.route("/")
@donor_required
def dashboard():
    donor = _current_donor()
    if donor is None:
        flash("No donor profile is linked to this account.", "error")
        return redirect(url_for("main.index"))
    return _render_dashboard(donor, tab=request.args.get("tab", "overview"))


@donor_bp.route("/profile", methods=["POST"])
@donor_required
def update_profile():
    donor = _current_donor()
    data, errors = validate_donor_form(request.form, require_password=False)
    if not errors:
        dup = db.query("SELECT 1 FROM users WHERE email = %s AND id <> %s",
                       (data["email"], g.user["id"]), one=True)
        if dup:
            errors["email"] = "Another account already uses this email."
    if errors:
        flash("Please correct the highlighted fields.", "error")
        return _render_dashboard(donor, errors, request.form, tab="profile", status=400)

    with db.transaction() as cur:
        cur.execute("UPDATE users SET email = %s WHERE id = %s", (data["email"], g.user["id"]))
        cur.execute(
            """UPDATE donors SET full_name=%s, age=%s, gender=%s, blood_group=%s, phone=%s,
                                 city=%s, availability=%s, share_contact=%s
               WHERE user_id=%s""",
            (data["full_name"], data["age"], data["gender"], data["blood_group"], data["phone"],
             data["city"], data["availability"], data["share_contact"], g.user["id"]),
        )
    audit.log_event("donor.profile_updated", "Updated own donor profile", subject=f"donor:{donor['id']}")
    flash("Your profile has been updated.", "success")
    return redirect(url_for("donor.dashboard", tab="profile"))


@donor_bp.route("/availability", methods=["POST"])
@donor_required
def update_availability():
    value = request.form.get("availability")
    if value not in AVAILABILITY:
        flash("Invalid availability value.", "error")
    else:
        db.execute("UPDATE donors SET availability = %s WHERE user_id = %s", (value, g.user["id"]))
        d = _current_donor()
        audit.log_event("donor.availability",
                        f"Donor {audit.donor_code(d['id'])} ({d['blood_group']}, {d['city']}) is now {value}",
                        public=True, subject=f"donor:{d['id']}")
        flash(f"Availability updated: you are now marked as {value}.", "success")
    return redirect(url_for("donor.dashboard"))


@donor_bp.route("/donation", methods=["POST"])
@donor_required
def log_donation():
    """Record a donation: when, at which hospital, and for whom (an emergency request or the blood bank)."""
    back = redirect(url_for("donor.dashboard", tab="donations"))
    donor = _current_donor()
    donation_date, error = validate_donation_date(request.form.get("donation_date"))
    hospital = " ".join(clean(request.form.get("hospital_name")).split())
    if not error and not HOSPITAL_RE.match(hospital):
        error = "Enter the hospital or blood bank where you donated."
    units = clean(request.form.get("units")) or "1"
    units = int(units) if units.isdigit() else 0
    if not error and units not in DONATION_UNIT_CHOICES:
        error = "Units donated must be 1 (standard donation) or 2 (double red-cell donation)."
    if not error and donor["last_donation_date"] and donation_date <= donor["last_donation_date"]:
        error = "This date is not later than your last recorded donation."

    req = None
    request_id = clean(request.form.get("request_id"))
    if not error and request_id:
        req = db.query("SELECT id, patient_name, blood_group, status FROM blood_requests WHERE id = %s",
                       (request_id,), one=True) if request_id.isdigit() else None
        if not req or req["status"] == "Rejected":
            error = "That emergency request was not found."
        elif req["blood_group"] not in _recipient_groups(donor["blood_group"]):
            error = f"{donor['blood_group']} blood is not a general match for a {req['blood_group']} request."
    if error:
        flash(error, "error")
        return back

    code = audit.donor_code(donor["id"])
    with db.transaction() as cur:
        cur.execute(
            """INSERT INTO donations (donor_id, donor_code, blood_group, donation_date, hospital_name,
                                      request_id, units, previous_last_donation)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (donor["id"], code, donor["blood_group"], donation_date, hospital, req["id"] if req else None,
             units, donor["last_donation_date"]))
        donation_id = cur.lastrowid
        # Just donated -> not available until the recovery interval has passed.
        cur.execute(
            """UPDATE donors SET last_donation_date = %s, total_donations = total_donations + 1,
                                 availability = 'Unavailable'
               WHERE id = %s""",
            (donation_date, donor["id"]))

    target = (f"for emergency request #{req['id']} (patient {audit.initials(req['patient_name'])}, {req['blood_group']})"
              if req else "to the blood bank")
    audit.log_event("donation.recorded",
                    f"Donor {code} ({donor['blood_group']}) gave {units} unit(s) at {hospital} {target} - awaiting verification",
                    public=True, subject=f"donation:{donation_id}")
    flash("Donation recorded. Thank you for saving lives! It shows as Pending until the hospital or an "
          "administrator verifies it. You are marked Unavailable for now.", "success")
    return back


@donor_bp.route("/password", methods=["POST"])
@donor_required
def change_password():
    user = db.query("SELECT password_hash FROM users WHERE id = %s", (g.user["id"],), one=True)
    if not check_password_hash(user["password_hash"], request.form.get("current_password") or ""):
        flash("Current password is incorrect.", "error")
        return redirect(url_for("donor.dashboard", tab="account"))
    errors = validate_password(request.form.get("password") or "", request.form.get("confirm_password") or "")
    if errors:
        flash(next(iter(errors.values())), "error")
        return redirect(url_for("donor.dashboard", tab="account"))
    db.execute("UPDATE users SET password_hash = %s WHERE id = %s",
               (generate_password_hash(request.form["password"]), g.user["id"]))
    flash("Password changed successfully.", "success")
    return redirect(url_for("donor.dashboard", tab="account"))


@donor_bp.route("/delete", methods=["POST"])
@donor_required
def delete_account():
    user = db.query("SELECT password_hash FROM users WHERE id = %s", (g.user["id"],), one=True)
    if not check_password_hash(user["password_hash"], request.form.get("confirm_password") or ""):
        flash("Password incorrect - your account was not deleted.", "error")
        return redirect(url_for("donor.dashboard", tab="account"))
    db.execute("DELETE FROM users WHERE id = %s", (g.user["id"],))  # cascades to donors
    audit.log_event("donor.account_deleted", "Deleted own account (past donation records are kept anonymously)")
    logout_user()
    flash("Your account and donor profile have been permanently deleted.", "success")
    return redirect(url_for("main.index"))
