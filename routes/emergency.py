"""Emergency blood requests - user-submitted, unverified until an admin reviews them."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

import audit
import database as db
from validators import BLOOD_GROUPS, clean, validate_request_form

emergency_bp = Blueprint("emergency", __name__, url_prefix="/emergency")


def _active_requests(blood_group=""):
    sql = """SELECT r.id, r.patient_name, r.blood_group, r.hospital_name, r.city, r.contact_number, r.required_date,
                    r.urgency, r.additional_info, r.status, r.is_test_data, r.created_at, r.units_needed, r.component,
                    v.units_received, v.units_still_needed, v.units_pending_verification
             FROM blood_requests r JOIN v_request_units v ON v.request_id = r.id
             WHERE r.status IN ('Unverified', 'Verified') AND r.required_date >= CURDATE()"""
    params = []
    if blood_group:
        sql += " AND r.blood_group = %s"
        params.append(blood_group)
    sql += " ORDER BY FIELD(r.urgency, 'Critical', 'High', 'Moderate'), r.required_date, r.created_at DESC LIMIT 50"
    return db.query(sql, params)


@emergency_bp.route("/", methods=["GET", "POST"])
def emergency():
    errors, form = {}, {}
    if request.method == "GET":   # pre-fill from "Request" links on the availability page
        form = {k: request.args[k] for k in ("blood_group", "component", "hospital_name") if request.args.get(k)}
    if request.method == "POST":
        form = request.form
        data, errors = validate_request_form(form)
        if not errors:
            request_id, _ = db.execute(
                """INSERT INTO blood_requests (patient_name, blood_group, hospital_name, city,
                       contact_number, required_date, urgency, units_needed, component, additional_info, submitted_by)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (data["patient_name"], data["blood_group"], data["hospital_name"], data["city"],
                 data["contact_number"], data["required_date"], data["urgency"], data["units_needed"], data["component"],
                 data["additional_info"], g.user["id"] if g.user else None),
            )
            audit.log_event(
                "request.created",
                f"New {data['urgency']} request #{request_id}: {data['units_needed']} unit(s) of {data['blood_group']} {data['component']} needed at "
                f"{data['hospital_name']}, {data['city']} (patient {audit.initials(data['patient_name'])}) - unverified",
                public=True, subject=f"request:{request_id}")
            flash("Your request was submitted. It is listed as UNVERIFIED until an administrator reviews it.", "success")
            return redirect(url_for("emergency.emergency") + "#requests")
        flash("Please correct the highlighted fields.", "error")

    bg = clean(request.args.get("blood_group")).upper()
    bg = bg if bg in BLOOD_GROUPS else ""
    return render_template(
        "emergency.html", requests=_active_requests(bg), errors=errors, form=form, bg_filter=bg,
    ), (400 if errors else 200)
