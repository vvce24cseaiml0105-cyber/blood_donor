"""Voluntary blood donation camps: listed publicly, created by hospital staff or the
admin, and donors can register that they will attend."""
from datetime import date, datetime, time

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

import audit
import database as db
import karnataka
from auth_utils import login_required, role_required
from validators import clean

camps_bp = Blueprint("camps", __name__, url_prefix="/camps")


def upcoming(organiser=None, limit=100):
    sql = """SELECT c.*, (SELECT COUNT(*) FROM camp_registrations r WHERE r.camp_id = c.id) AS registered
             FROM donation_camps c WHERE c.camp_date >= CURDATE()"""
    params = []
    if organiser:
        sql += " AND c.organiser = %s"
        params.append(organiser)
    sql += " ORDER BY c.camp_date, c.start_time LIMIT %s"
    params.append(limit)
    return db.query(sql, params)


def _my_donor_id():
    if not g.get("user") or g.user["role"] != "donor":
        return None
    row = db.query("SELECT id FROM donors WHERE user_id = %s", (g.user["id"],), one=True)
    return row["id"] if row else None


def _organiser_for_user():
    """Hospital staff organise camps for their own hospital; the admin for any."""
    if g.user["role"] == "hospital":
        row = db.query("SELECT hospital_name FROM hospital_staff WHERE user_id = %s", (g.user["id"],), one=True)
        return row["hospital_name"] if row else None
    return None


@camps_bp.route("/")
def camps():
    donor_id = _my_donor_id()
    mine = set()
    if donor_id:
        mine = {r["camp_id"] for r in db.query("SELECT camp_id FROM camp_registrations WHERE donor_id = %s",
                                                (donor_id,))}
    organiser = request.args.get("organiser", "")
    can_create = bool(g.get("user") and g.user["role"] in ("admin", "hospital"))
    return render_template(
        "camps.html", camps=upcoming(organiser or None), mine=mine, organiser=organiser, can_create=can_create,
        fixed_organiser=_organiser_for_user() if can_create else None,
        hospitals=karnataka.hospital_names(), today_iso=date.today().isoformat(),
        past=db.query("""SELECT c.*, (SELECT COUNT(*) FROM camp_registrations r WHERE r.camp_id = c.id) AS registered
                         FROM donation_camps c WHERE c.camp_date < CURDATE() ORDER BY c.camp_date DESC LIMIT 10"""),
    )


@camps_bp.route("/new", methods=["POST"])
@role_required("admin", "hospital")
def create():
    f = request.form
    organiser = _organiser_for_user() or " ".join(clean(f.get("organiser")).split())
    title = " ".join(clean(f.get("title")).split())[:150]
    venue = " ".join(clean(f.get("venue")).split())[:200]
    town = clean(f.get("town"))
    contact = clean(f.get("contact"))[:40] or None
    try:
        camp_date = date.fromisoformat(clean(f.get("camp_date")))
        start, end = time.fromisoformat(clean(f.get("start_time"))), time.fromisoformat(clean(f.get("end_time")))
    except ValueError:
        flash("Enter a valid date and start / end time.", "error")
        return redirect(url_for("camps.camps"))
    errors = []
    if organiser not in karnataka.hospital_names():
        errors.append("Choose the organising hospital.")
    if len(title) < 4 or len(venue) < 4:
        errors.append("Enter a title and a venue.")
    if town not in karnataka.MYSURU_TOWNS:
        errors.append("Choose a town in Mysuru district.")
    if camp_date < date.today():
        errors.append("The camp date cannot be in the past.")
    if end <= start:
        errors.append("End time must be after the start time.")
    if errors:
        flash(" ".join(errors), "error")
        return redirect(url_for("camps.camps"))
    camp_id, _ = db.execute(
        """INSERT INTO donation_camps (title, organiser, venue, town, camp_date, start_time, end_time, contact, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (title, organiser, venue, town, camp_date, start, end, contact, g.user["id"]))
    audit.log_event("camp.created", f"Blood donation camp '{title}' by {organiser} on {camp_date:%d %b %Y} at {venue}, {town}",
                    public=True, subject=f"camp:{camp_id}")
    flash("Camp published.", "success")
    return redirect(url_for("camps.camps"))


@camps_bp.route("/<int:camp_id>/register", methods=["POST"])
@login_required
def register(camp_id):
    donor_id = _my_donor_id()
    if not donor_id:
        flash("Only registered donors can sign up for a camp.", "info")
        return redirect(url_for("camps.camps"))
    camp = db.query("SELECT * FROM donation_camps WHERE id = %s AND camp_date >= CURDATE()", (camp_id,), one=True)
    if not camp:
        flash("Camp not found.", "error")
        return redirect(url_for("camps.camps"))
    if request.form.get("action") == "cancel":
        db.execute("DELETE FROM camp_registrations WHERE camp_id = %s AND donor_id = %s", (camp_id, donor_id))
        flash("Registration cancelled.", "success")
    else:
        db.execute("INSERT IGNORE INTO camp_registrations (camp_id, donor_id) VALUES (%s, %s)", (camp_id, donor_id))
        audit.log_event("camp.registered", f"A donor registered for camp '{camp['title']}' on {camp['camp_date']:%d %b}",
                        subject=f"camp:{camp_id}")
        flash(f"You’re registered for {camp['title']} on {camp['camp_date']:%d %b %Y}. Thank you!", "success")
    return redirect(url_for("camps.camps"))
