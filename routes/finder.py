"""Donor-finder account: profile, own emergency requests (with units issued) and login history."""
from flask import Blueprint, flash, g, redirect, render_template, url_for

import audit
import database as db
from auth_utils import role_required

finder_bp = Blueprint("finder", __name__, url_prefix="/finder")
finder_required = role_required("finder")


@finder_bp.route("/")
@finder_required
def dashboard():
    finder = db.query(
        """SELECT f.*, u.email, u.created_at AS member_since, u.last_login_at
           FROM finders f JOIN users u ON u.id = f.user_id WHERE f.user_id = %s""",
        (g.user["id"],), one=True)
    if finder is None:
        flash("No donor-finder profile is linked to this account.", "error")
        return redirect(url_for("main.index"))
    my_requests = db.query(
        """SELECT r.id, r.patient_name, r.blood_group, r.hospital_name, r.city, r.required_date,
                  r.urgency, r.status, r.created_at,
                  (SELECT COUNT(*) FROM blood_units u WHERE u.issued_request_id = r.id) AS units_issued,
                  (SELECT COUNT(*) FROM donations d WHERE d.request_id = r.id AND d.status <> 'Rejected') AS donations
           FROM blood_requests r WHERE r.submitted_by = %s ORDER BY r.created_at DESC""",
        (g.user["id"],))
    return render_template("finder_dashboard.html", finder=finder, my_requests=my_requests,
                           logins=audit.login_history(g.user["id"], limit=50))
