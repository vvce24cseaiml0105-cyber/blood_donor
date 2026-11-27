"""Hospital / blood-bank staff: keep their hospital's stock up to date, verify donations
made there, and issue units to emergency requests at their hospital."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

import audit
import database as db
import donation_review
import stock
from auth_utils import role_required
from validators import BLOOD_GROUPS, REQUEST_STATUSES, clean

hospital_bp = Blueprint("hospital", __name__, url_prefix="/hospital")
hospital_required = role_required("hospital")

MAX_LEVEL = 999


def _staff():
    return db.query(
        """SELECT s.*, u.email FROM hospital_staff s JOIN users u ON u.id = s.user_id
           WHERE s.user_id = %s""", (g.user["id"],), one=True)


def _back():
    return redirect(url_for("hospital.dashboard"))


@hospital_bp.route("/")
@hospital_required
def dashboard():
    staff = _staff()
    if staff is None:
        flash("No hospital is linked to this account. Ask the administrator.", "error")
        return redirect(url_for("main.index"))
    h = staff["hospital_name"]
    component = request.args.get("component", stock.DEFAULT_COMPONENT)
    if component not in stock.COMPONENTS:
        component = stock.DEFAULT_COMPONENT
    summary = db.query("SELECT * FROM v_blood_stock WHERE hospital_name = %s AND component = %s", (h, component))
    by_group = {r["blood_group"]: r for r in summary}
    return render_template(
        "hospital_dashboard.html", staff=staff,
        levels=stock.hospital_levels(h, component), by_group=by_group, component=component,
        all_levels={c: sum(stock.hospital_levels(h, c).values()) for c in stock.COMPONENTS},
        alerts=stock.expiry_alerts(hospital=h),
        last=stock.last_checkins().get(h),
        checkins=db.query("SELECT * FROM stock_checkins WHERE hospital_name = %s ORDER BY id DESC LIMIT 15", (h,)),
        pending=db.query(
            """SELECT dn.*, r.patient_name FROM donations dn LEFT JOIN blood_requests r ON r.id = dn.request_id
               WHERE dn.hospital_name = %s AND dn.status = 'Pending' ORDER BY dn.created_at""", (h,)),
        requests=db.query(
            """SELECT * FROM v_request_units WHERE hospital_name = %s AND status IN ('Unverified', 'Verified')
               ORDER BY FIELD(urgency, 'Critical', 'High', 'Moderate'), required_date""", (h,)),
        logins=audit.login_history(g.user["id"], limit=10),
    )


@hospital_bp.route("/stock", methods=["POST"])
@hospital_required
def update_stock():
    """Set current units per blood group, or confirm the figures are unchanged."""
    staff = _staff()
    component = request.form.get("component", stock.DEFAULT_COMPONENT)
    if component not in stock.COMPONENTS:
        flash("Choose a blood component.", "error")
        return _back()
    levels = {}
    for bg in BLOOD_GROUPS:
        raw = clean(request.form.get(f"level_{bg}"))
        if raw == "":
            continue
        if not raw.isdigit() or int(raw) > MAX_LEVEL:
            flash(f"Units for {bg} must be a whole number from 0 to {MAX_LEVEL}.", "error")
            return redirect(url_for("hospital.dashboard", component=component))
        levels[bg] = int(raw)
    name = f"{staff['staff_name']} ({staff['hospital_name']})"
    changes = stock.set_levels(staff["hospital_name"], levels, user_id=g.user["id"], confirmed_by=name,
                               component=component)
    total = sum(stock.hospital_levels(staff["hospital_name"]).values())
    if changes:
        summary = (f"{staff['hospital_name']} updated its {component} stock: {', '.join(changes)} "
                   f"(total {total} units of all components)")
        flash("Stock updated: " + ", ".join(changes) + ".", "success")
    else:
        summary = f"{staff['hospital_name']} confirmed its blood stock is current ({total} units)"
        flash("Stock confirmed as current. Thank you.", "success")
    audit.log_event("stock.checkin", summary, public=True, subject=f"hospital:{staff['hospital_name']}")
    return redirect(url_for("hospital.dashboard", component=component))


@hospital_bp.route("/donations/<int:donation_id>/<action>", methods=["POST"])
@hospital_required
def review_donation(donation_id, action):
    staff = _staff()
    ok, msg = donation_review.review(donation_id, action, reviewer_user=g.user["id"],
                                     reviewer_name=staff["hospital_name"], hospital=staff["hospital_name"])
    flash(msg, "success" if ok else "error")
    return _back()


@hospital_bp.route("/issue", methods=["POST"])
@hospital_required
def issue():
    staff = _staff()
    rid, count = clean(request.form.get("request_id")), clean(request.form.get("units"))
    if not rid.isdigit() or not count.isdigit() or not 1 <= int(count) <= stock.MAX_UNITS_PER_ENTRY:
        flash("Choose a request and a number of units.", "error")
        return _back()
    issued, error, req = stock.issue_to_request(int(rid), int(count), only_hospital=staff["hospital_name"])
    if error:
        flash(error, "error")
        return _back()
    audit.log_event("stock.issued",
                    f"{issued} unit(s) of {req['blood_group']} issued to emergency request #{req['id']} "
                    f"by {staff['hospital_name']}", public=True, subject=f"request:{req['id']}")
    msg = f"{issued} unit(s) issued to request #{req['id']}."
    if donation_review.check_fulfilment(req["id"], by=staff["hospital_name"]):
        msg += " It now has all the units it needs and is marked Fulfilled."
    flash(msg, "success")
    return _back()


@hospital_bp.route("/requests/<int:request_id>/status", methods=["POST"])
@hospital_required
def request_status(request_id):
    """Staff confirm (Verified) or close (Fulfilled / Rejected) requests at their own hospital."""
    staff = _staff()
    status = request.form.get("status")
    if status not in REQUEST_STATUSES:
        flash("Invalid status.", "error")
        return _back()
    exists = db.query("SELECT 1 FROM blood_requests WHERE id = %s AND hospital_name = %s",
                      (request_id, staff["hospital_name"]), one=True)
    if exists:
        db.execute("UPDATE blood_requests SET status = %s WHERE id = %s", (status, request_id))
        audit.log_event("request.status", f"Emergency request #{request_id} marked {status} by {staff['hospital_name']}",
                        public=True, subject=f"request:{request_id}")
        flash(f"Request #{request_id} marked {status}.", "success")
    else:
        flash("Request not found at your hospital.", "error")
    return _back()
