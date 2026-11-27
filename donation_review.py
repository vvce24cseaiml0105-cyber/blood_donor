"""Shared rules for reviewing donations and tracking each request's units.

Used by both administrators and hospital staff, so the same rules apply
whoever confirms a donation:
  * Verified -> the donated units go into stock at that hospital, and count
    toward the linked emergency request.
  * Rejected -> the donation is undone in the donor's totals.
  * A request whose units received (verified donations + units issued from
    stock) reach units needed is marked Fulfilled automatically.
"""
import audit
import database as db
import stock


def request_progress(request_id):
    """Row from v_request_units: units needed / received / still needed / pending."""
    return db.query("SELECT * FROM v_request_units WHERE request_id = %s", (request_id,), one=True)


def check_fulfilment(request_id, by):
    """Mark the request Fulfilled once enough units have arrived. Returns True if it changed."""
    p = request_progress(request_id)
    if not p or p["status"] not in ("Unverified", "Verified") or p["units_still_needed"] > 0:
        return False
    db.execute("UPDATE blood_requests SET status = 'Fulfilled' WHERE id = %s", (request_id,))
    audit.log_event("request.fulfilled",
                    f"Emergency request #{request_id} fulfilled: {int(p['units_received'])} of "
                    f"{p['units_needed']} unit(s) of {p['blood_group']} received ({by})",
                    public=True, subject=f"request:{request_id}")
    return True


def review(donation_id, action, *, reviewer_user, reviewer_name, admin_id=None, hospital=None):
    """Verify or reject a pending donation. `hospital` limits staff to their own hospital.
    Returns (ok, message)."""
    if action not in ("verify", "reject"):
        return False, "Unknown action."
    dn = db.query("SELECT * FROM donations WHERE id = %s", (donation_id,), one=True)
    if not dn or (hospital and dn["hospital_name"] != hospital):
        return False, "Donation not found."
    if dn["status"] != "Pending":
        return False, f"Donation #{donation_id} was already {dn['status'].lower()}."

    status = "Verified" if action == "verify" else "Rejected"
    with db.transaction() as cur:
        cur.execute(
            """UPDATE donations SET status = %s, verified_by = %s, verified_by_user = %s,
                                    verified_by_name = %s, verified_at = NOW() WHERE id = %s""",
            (status, admin_id, reviewer_user, reviewer_name, donation_id))
        if status == "Verified":
            stock.add_units(cur, dn["blood_group"], dn["hospital_name"], dn["units"], dn["donation_date"],
                            "Donation", donation_id=donation_id)
        elif dn["donor_id"]:
            # Undo its effect on the donor's totals; if it was their latest donation,
            # go back to the newest remaining donation (or the date they had before).
            cur.execute("SELECT last_donation_date FROM donors WHERE id = %s", (dn["donor_id"],))
            current = cur.fetchone()
            new_last = current["last_donation_date"] if current else None
            if new_last == dn["donation_date"]:
                cur.execute("""SELECT MAX(donation_date) AS d FROM donations
                               WHERE donor_id = %s AND status <> 'Rejected' AND id <> %s""",
                            (dn["donor_id"], donation_id))
                remaining = cur.fetchone()["d"]
                candidates = [d for d in (remaining, dn["previous_last_donation"]) if d]
                new_last = max(candidates) if candidates else None
            cur.execute("""UPDATE donors SET total_donations = GREATEST(total_donations - 1, 0),
                                             last_donation_date = %s WHERE id = %s""",
                        (new_last, dn["donor_id"]))

    target = f"for request #{dn['request_id']}" if dn["request_id"] else "to the blood bank"
    audit.log_event(f"donation.{status.lower()}",
                    f"Donation #{donation_id} by {dn['donor_code']} ({dn['units']} unit(s) of {dn['blood_group']}) "
                    f"at {dn['hospital_name']} {target} {status.lower()} by {reviewer_name}",
                    public=True, subject=f"donation:{donation_id}")
    msg = f"Donation #{donation_id} marked {status}."
    if status == "Verified":
        msg += f" {dn['units']} unit(s) of {dn['blood_group']} added to stock at {dn['hospital_name']}."
        if dn["request_id"] and check_fulfilment(dn["request_id"], by=reviewer_name):
            msg += f" Request #{dn['request_id']} now has all the units it needs and is marked Fulfilled."
    return True, msg
