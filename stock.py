"""Blood stock: units of blood (and blood components) in hospitals / blood banks.

Every unit is one row in `blood_units`, with its blood group, COMPONENT and expiry.
Units come from verified donations (1 donation = 1 unit of whole blood) or from
stock that a hospital's staff or an administrator enter. Units leave stock when
issued to a request / used at the hospital, or when they expire.

Units left = status 'Available' and not yet expired.
"""
from datetime import date, timedelta

import database as db
from validators import BLOOD_GROUPS, COMPATIBLE_DONORS

# Shelf life by component (typical storage: whole blood CPDA-1, red cells in
# SAGM, platelets at 20-24 °C with agitation, plasma/cryo frozen).
COMPONENTS = {
    "Whole Blood": 35,
    "Packed Red Blood Cells": 42,
    "Platelets": 5,
    "Fresh Frozen Plasma": 365,
    "Cryoprecipitate": 365,
}
DEFAULT_COMPONENT = "Whole Blood"
SHELF_LIFE_DAYS = COMPONENTS[DEFAULT_COMPONENT]
MAX_UNITS_PER_ENTRY = 50
EXPIRY_ALERT_DAYS = 3

RED_CELL = ("Whole Blood", "Packed Red Blood Cells")
PLASMA = ("Fresh Frozen Plasma", "Cryoprecipitate")
# Plasma compatibility runs the other way to red cells: AB plasma suits everyone.
_PLASMA_ABO = {"O": ("O", "A", "B", "AB"), "A": ("A", "AB"), "B": ("B", "AB"), "AB": ("AB",)}


def compatible_groups(recipient, component):
    """Blood groups whose `component` a `recipient` can generally receive (reference only -
    the blood bank always cross-matches). Platelets: ABO-identical is preferred."""
    if component in PLASMA:
        abo = recipient.rstrip("+-")
        return [g for g in BLOOD_GROUPS if g.rstrip("+-") in _PLASMA_ABO[abo]]
    if component == "Platelets":
        return [recipient]
    return list(COMPATIBLE_DONORS[recipient])


def _avail(alias=""):
    p = f"{alias}." if alias else ""
    return f"{p}status = 'Available' AND {p}expires_on >= CURDATE()"


def add_units(cur, blood_group, hospital_name, count, collected_on, source, donation_id=None,
              component=DEFAULT_COMPONENT, is_demo=False):
    """Insert `count` available units. Uses the caller's transaction cursor. Returns the expiry date."""
    expires_on = collected_on + timedelta(days=COMPONENTS[component])
    for _ in range(count):
        cur.execute(
            """INSERT INTO blood_units (blood_group, component, hospital_name, source, donation_id,
                                        collected_on, expires_on, is_demo)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (blood_group, component, hospital_name, source, donation_id, collected_on, expires_on, int(is_demo)))
    return expires_on


def _component_filter(component):
    return (" AND component = %s", [component]) if component else ("", [])


def by_group(component=None):
    """{blood_group: units available now} (all components unless one is given)."""
    extra, params = _component_filter(component)
    rows = db.query(f"SELECT blood_group, COUNT(*) AS n FROM blood_units WHERE {_avail()}{extra} GROUP BY blood_group",
                    params)
    out = {bg: 0 for bg in BLOOD_GROUPS}
    for r in rows:
        out[r["blood_group"]] = int(r["n"])
    return out


def by_component():
    """{component: units available now}."""
    rows = db.query(f"SELECT component, COUNT(*) AS n FROM blood_units WHERE {_avail()} GROUP BY component")
    out = {c: 0 for c in COMPONENTS}
    for r in rows:
        out[r["component"]] = int(r["n"])
    return out


def by_hospital():
    """{hospital_name: units available now (all components)}."""
    rows = db.query(f"SELECT hospital_name, COUNT(*) AS n FROM blood_units WHERE {_avail()} GROUP BY hospital_name")
    return {r["hospital_name"]: int(r["n"]) for r in rows}


def summary():
    """Per blood group, all components: available, expiring within 7 days, issued, expired-not-discarded."""
    rows = db.query(
        """SELECT blood_group,
                  SUM(status = 'Available' AND expires_on >= CURDATE())                         AS available,
                  SUM(status = 'Available' AND expires_on BETWEEN CURDATE() AND CURDATE() + INTERVAL 7 DAY) AS expiring,
                  SUM(status = 'Issued')                                                         AS issued,
                  SUM(status = 'Available' AND expires_on < CURDATE())                          AS expired
           FROM blood_units GROUP BY blood_group""")
    out = {bg: {"available": 0, "expiring": 0, "issued": 0, "expired": 0} for bg in BLOOD_GROUPS}
    for r in rows:
        out[r["blood_group"]] = {k: int(r[k] or 0) for k in ("available", "expiring", "issued", "expired")}
    return out


def matrix():
    """{component: {blood_group: units available}} - the full availability grid."""
    rows = db.query(f"""SELECT component, blood_group, COUNT(*) AS n FROM blood_units WHERE {_avail()}
                        GROUP BY component, blood_group""")
    out = {c: {bg: 0 for bg in BLOOD_GROUPS} for c in COMPONENTS}
    for r in rows:
        out[r["component"]][r["blood_group"]] = int(r["n"])
    return out


def hospital_matrices():
    """{hospital: {component: {blood_group: units}}} for every hospital holding stock."""
    rows = db.query(f"""SELECT hospital_name, component, blood_group, COUNT(*) AS n FROM blood_units
                        WHERE {_avail()} GROUP BY hospital_name, component, blood_group""")
    out = {}
    for r in rows:
        h = out.setdefault(r["hospital_name"], {c: {bg: 0 for bg in BLOOD_GROUPS} for c in COMPONENTS})
        h[r["component"]][r["blood_group"]] = int(r["n"])
    return out


def hospital_levels(hospital_name, component=None):
    """{blood_group: units available now} at one hospital (one component, or all)."""
    extra, params = _component_filter(component)
    rows = db.query(
        f"""SELECT blood_group, COUNT(*) AS n FROM blood_units
            WHERE hospital_name = %s AND {_avail()}{extra} GROUP BY blood_group""", [hospital_name, *params])
    out = {bg: 0 for bg in BLOOD_GROUPS}
    for r in rows:
        out[r["blood_group"]] = int(r["n"])
    return out


def availability(groups=None, component=None):
    """Per hospital: units of the given groups/component available now, soonest expiry, by-group counts.
    Returns {hospital_name: {"units": n, "groups": {bg: n}, "expiring_soon": n, "next_expiry": date}}."""
    where, params = [_avail()], []
    if groups:
        where.append("blood_group IN (" + ", ".join(["%s"] * len(groups)) + ")")
        params.extend(groups)
    if component:
        where.append("component = %s")
        params.append(component)
    rows = db.query(
        f"""SELECT hospital_name, blood_group, COUNT(*) AS n, MIN(expires_on) AS next_expiry,
                   SUM(expires_on <= CURDATE() + INTERVAL {EXPIRY_ALERT_DAYS} DAY) AS soon
            FROM blood_units WHERE {' AND '.join(where)} GROUP BY hospital_name, blood_group""", params)
    out = {}
    for r in rows:
        h = out.setdefault(r["hospital_name"], {"units": 0, "groups": {}, "expiring_soon": 0, "next_expiry": None})
        h["units"] += int(r["n"])
        h["groups"][r["blood_group"]] = int(r["n"])
        h["expiring_soon"] += int(r["soon"] or 0)
        if h["next_expiry"] is None or r["next_expiry"] < h["next_expiry"]:
            h["next_expiry"] = r["next_expiry"]
    return out


def issue_to_request(request_id, count, only_hospital=None):
    """Issue `count` units of the request's blood group AND component, nearest-expiry first,
    preferring the request's own hospital (or ONLY `only_hospital`'s stock, for hospital staff).
    Returns (issued_count, error_message_or_None, request)."""
    req = db.query("SELECT id, blood_group, component, hospital_name, status FROM blood_requests WHERE id = %s",
                   (request_id,), one=True)
    if not req:
        return 0, "Emergency request not found.", None
    if only_hospital and req["hospital_name"] != only_hospital:
        return 0, "That request is not at your hospital.", req
    if req["status"] in ("Fulfilled", "Rejected"):
        return 0, f"Request #{request_id} is already {req['status'].lower()}.", req
    still = db.query("SELECT units_still_needed AS n FROM v_request_units WHERE request_id = %s",
                     (request_id,), one=True)["n"]
    if count > still:
        return 0, f"Request #{request_id} needs only {int(still)} more unit(s).", req
    with db.transaction() as cur:
        cur.execute(
            f"""SELECT id FROM blood_units
                WHERE {_avail()} AND blood_group = %s AND component = %s
                  AND (%s IS NULL OR hospital_name = %s)
                ORDER BY (hospital_name = %s) DESC, expires_on, id
                LIMIT %s FOR UPDATE""",
            (req["blood_group"], req["component"], only_hospital, only_hospital, req["hospital_name"], count))
        ids = [r["id"] for r in cur.fetchall()]
        if len(ids) < count:
            cur.connection.rollback()
            return 0, (f"Only {len(ids)} unit(s) of {req['blood_group']} {req['component']} are in stock - "
                       f"cannot issue {count}."), req
        cur.execute(
            "UPDATE blood_units SET status = 'Issued', issued_request_id = %s, issued_at = NOW() "
            "WHERE id IN (" + ", ".join(["%s"] * len(ids)) + ")",
            [request_id, *ids])
    return len(ids), None, req


def set_levels(hospital_name, levels, *, user_id, confirmed_by, component=DEFAULT_COMPONENT):
    """A hospital reports how many units of `component` it holds now, per blood group.
    More than recorded -> new 'Stock entry' units (collected today).
    Fewer than recorded -> the nearest-expiry units are marked Issued (used at the hospital).
    Always records a check-in, so the public can see how fresh the figures are.
    Returns a list of change strings like 'O+ 4→6'."""
    current = hospital_levels(hospital_name, component)
    changes = []
    with db.transaction() as cur:
        for bg in BLOOD_GROUPS:
            target = levels.get(bg)
            if target is None or target == current[bg]:
                continue
            if target > current[bg]:
                add_units(cur, bg, hospital_name, target - current[bg], date.today(), "Stock entry",
                          component=component)
            else:
                cur.execute(
                    f"""SELECT id FROM blood_units
                        WHERE hospital_name = %s AND blood_group = %s AND component = %s AND {_avail()}
                        ORDER BY expires_on, id LIMIT %s FOR UPDATE""",
                    (hospital_name, bg, component, current[bg] - target))
                ids = [r["id"] for r in cur.fetchall()]
                if ids:
                    cur.execute("UPDATE blood_units SET status = 'Issued', issued_at = NOW() WHERE id IN ("
                                + ", ".join(["%s"] * len(ids)) + ")", ids)
            changes.append(f"{bg} {current[bg]}→{target}")
        cur.execute(f"SELECT COUNT(*) AS n FROM blood_units WHERE hospital_name = %s AND {_avail()}",
                    (hospital_name,))
        total = int(cur.fetchone()["n"])
        label = (component + ": " + ", ".join(changes)) if changes else "no change"
        cur.execute(
            """INSERT INTO stock_checkins (hospital_name, user_id, confirmed_by, units_total, changes)
               VALUES (%s, %s, %s, %s, %s)""",
            (hospital_name, user_id, confirmed_by, total, label[:255]))
    return changes


def last_checkins():
    """{hospital_name: row of v_hospital_last_checkin}."""
    return {r["hospital_name"]: r for r in db.query("SELECT * FROM v_hospital_last_checkin")}


def expiry_alerts(days=EXPIRY_ALERT_DAYS, hospital=None):
    """Units expiring within `days`, grouped, each with open requests ELSEWHERE that could use them -
    a transfer there instead of discarding reduces wastage."""
    params = [days]
    where = ""
    if hospital:
        where, params = " AND u.hospital_name = %s", [days, hospital]
    batches = db.query(
        f"""SELECT u.hospital_name, u.blood_group, u.component, COUNT(*) AS units, MIN(u.expires_on) AS expires_on
            FROM blood_units u
            WHERE {_avail('u')} AND u.expires_on <= CURDATE() + INTERVAL %s DAY{where}
            GROUP BY u.hospital_name, u.blood_group, u.component
            ORDER BY MIN(u.expires_on)""", params)
    for b in batches:
        b["suggestions"] = db.query(
            """SELECT v.request_id, v.hospital_name, v.urgency, v.units_still_needed
               FROM v_request_units v JOIN blood_requests r ON r.id = v.request_id
               WHERE v.status IN ('Unverified', 'Verified') AND v.units_still_needed > 0
                 AND r.component = %s AND r.blood_group = %s AND v.hospital_name <> %s
               ORDER BY FIELD(v.urgency, 'Critical', 'High', 'Moderate') LIMIT 3""",
            (b["component"], b["blood_group"], b["hospital_name"]))
    return batches


def discard_expired():
    """Mark every expired, still-'Available' unit as Discarded. Returns how many."""
    _, n = db.execute(
        "UPDATE blood_units SET status = 'Discarded' WHERE status = 'Available' AND expires_on < CURDATE()")
    return n


def recent_units(limit=100):
    return db.query(
        """SELECT u.*, r.patient_name FROM blood_units u
           LEFT JOIN blood_requests r ON r.id = u.issued_request_id
           ORDER BY u.id DESC LIMIT %s""", (limit,))


def trace(unit_id):
    """A unit's public journey: source donation (pseudonymous donor) -> stock -> issued / expired."""
    return db.query(
        """SELECT u.*, dn.donor_code, dn.donation_date, dn.verified_by_name, dn.verified_at,
                  r.hospital_name AS request_hospital, r.blood_group AS request_group, r.urgency,
                  r.status AS request_status
           FROM blood_units u
           LEFT JOIN donations dn ON dn.id = u.donation_id
           LEFT JOIN blood_requests r ON r.id = u.issued_request_id
           WHERE u.id = %s""", (unit_id,), one=True)


def has_demo_data():
    return bool(db.scalar("SELECT EXISTS(SELECT 1 FROM blood_units WHERE is_demo = 1)"))


def today():
    return date.today()
