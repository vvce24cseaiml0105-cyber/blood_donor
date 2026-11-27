"""Live, transparent blood status - refreshed every few seconds.

Portals such as e-RaktKosh depend on blood banks updating their figures, which
can happen only about once a day. Here every action is recorded the moment it
happens, and this page pulls new figures and log entries every 5 seconds.
"""
from datetime import datetime
from urllib.parse import quote_plus

from flask import Blueprint, jsonify, render_template, request

import audit
import database as db
import karnataka
import stock
from validators import BLOOD_GROUPS

live_bp = Blueprint("live", __name__)

REFRESH_SECONDS = 5


def live_snapshot():
    """Current figures - read straight from the database on every call."""
    rows = db.query(
        """SELECT d.blood_group, COUNT(*) AS n FROM donors d JOIN users u ON u.id = d.user_id
           WHERE u.is_active = 1 AND d.availability = 'Available' GROUP BY d.blood_group"""
    )
    available = {bg: 0 for bg in BLOOD_GROUPS}
    for r in rows:
        available[r["blood_group"]] = r["n"]
    counts = db.query(
        """SELECT
             (SELECT COUNT(*) FROM blood_requests
                WHERE status IN ('Unverified', 'Verified') AND required_date >= CURDATE())          AS open_requests,
             (SELECT COUNT(*) FROM blood_requests
                WHERE status IN ('Unverified', 'Verified') AND required_date >= CURDATE()
                  AND urgency = 'Critical')                                                     AS critical,
             (SELECT COUNT(*) FROM donations WHERE DATE(created_at) = CURDATE())                AS donations_today,
             (SELECT COUNT(*) FROM donations WHERE status = 'Pending')                          AS pending,
             (SELECT COUNT(*) FROM donations WHERE status = 'Verified')                         AS verified""",
        one=True,
    )
    units = stock.by_group()
    return {"available": available, "units": units, "units_total": sum(units.values()),
            **{k: int(v or 0) for k, v in counts.items()}}


def _event_json(e):
    return {"id": e["id"], "time": e["created_at"].strftime("%d %b %Y, %H:%M:%S"),
            "type": e["event_type"], "summary": e["summary"], "hash": e["entry_hash"][:12]}


@live_bp.route("/live")
def live():
    return render_template(
        "live.html", snapshot=live_snapshot(), events=audit.public_feed(limit=40),
        chain=audit.verify_chain(), refresh=REFRESH_SECONDS, now=datetime.now(),
    )


@live_bp.route("/api/live")
def api_live():
    """Polled by /live. `after` = id of the newest event the page already shows."""
    after = request.args.get("after", "0")
    after = int(after) if after.isdigit() else 0
    events = audit.public_feed(after_id=after, limit=40)
    resp = jsonify({
        "server_time": datetime.now().strftime("%H:%M:%S"),
        "snapshot": live_snapshot(),
        "events": [_event_json(e) for e in events],
        "chain": audit.verify_chain(),
    })
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------------------------
# Blood availability search - by blood group, component and compatibility,
# with each hospital's stock freshness, contacts and (in the browser) distance.
# ---------------------------------------------------------------------------
def _freshness(confirmed_at, now):
    if not confirmed_at:
        return {"label": "Never confirmed by hospital", "level": "never"}
    hours = (now - confirmed_at).total_seconds() / 3600
    if hours < 1:
        text = f"{max(int(hours * 60), 1)} min ago"
    elif hours < 48:
        text = f"{int(hours)} h ago"
    else:
        text = f"{int(hours // 24)} days ago"
    return {"label": f"Confirmed {text}", "level": "fresh" if hours <= 24 else "stale"}


@live_bp.route("/availability")
def availability():
    bg = (request.args.get("blood_group") or "").upper()
    bg = bg if bg in BLOOD_GROUPS else ""
    component = request.args.get("component", "")
    component = component if component in stock.COMPONENTS else ""
    compatible = request.args.get("compatible") in ("1", "on", "true")
    groups = None
    if bg:
        groups = stock.compatible_groups(bg, component or stock.DEFAULT_COMPONENT) if compatible else [bg]

    found = stock.availability(groups, component or None)
    checkins = stock.last_checkins()
    now = datetime.now()
    rows = []
    for h in karnataka.MYSURU_HOSPITALS:
        info = karnataka.hospital(h["name"])
        a = found.get(h["name"], {"units": 0, "groups": {}, "expiring_soon": 0, "next_expiry": None})
        c = checkins.get(h["name"])
        rows.append({**info, **a, "freshness": _freshness(c["last_confirmed"] if c else None, now),
                     "maps_url": "https://www.google.com/maps/search/?api=1&query="
                                 + quote_plus(f"{h['name']}, {h['area']}, Mysuru")})
    rows.sort(key=lambda r: (-r["units"], r["name"]))
    matrix = stock.matrix()
    return render_template(
        "availability.html", rows=rows, matrix=matrix, groups=groups,
        matrix_total=sum(sum(row.values()) for row in matrix.values()),
        filters={"blood_group": bg, "component": component, "compatible": compatible},
        total=sum(r["units"] for r in rows),
    )


@live_bp.route("/directory")
def directory():
    """Blood-centre directory: category, distance (in the browser), contacts, stock and camps per centre."""
    from routes.camps import upcoming

    town = request.args.get("town", "")
    town = town if town in karnataka.MYSURU_TOWNS else ""
    checkins = stock.last_checkins()
    matrices = stock.hospital_matrices()
    camps = {}
    for c in upcoming():
        camps.setdefault(c["organiser"], []).append(c)
    now = datetime.now()
    centres = []
    for h in karnataka.MYSURU_HOSPITALS:
        info = karnataka.hospital(h["name"])
        m = matrices.get(h["name"])
        c = checkins.get(h["name"])
        centres.append({
            **info, "town": "Mysuru",
            "matrix": m, "units": sum(sum(r.values()) for r in m.values()) if m else 0,
            "freshness": _freshness(c["last_confirmed"] if c else None, now),
            "camps": camps.get(h["name"], []),
            "maps_url": "https://www.google.com/maps/search/?api=1&query="
                        + quote_plus(f"{h['name']}, {h['area']}, Mysuru"),
        })
    if town and town != "Mysuru":
        centres = []   # every listed centre is in Mysuru city for now
    return render_template("directory.html", centres=centres, town=town)


@live_bp.route("/trace")
def trace():
    """Follow one unit from donation to patient (personal details hidden)."""
    raw = (request.args.get("unit") or "").strip().upper().replace("U-", "")
    unit = stock.trace(int(raw)) if raw.isdigit() else None
    return render_template("trace.html", unit=unit, query=request.args.get("unit", ""),
                           today=datetime.now().date())
