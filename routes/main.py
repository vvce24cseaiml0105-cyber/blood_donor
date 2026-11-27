"""Public pages: home, donor search (page, HTML fragment, JSON API), health check."""
from urllib.parse import quote_plus

from flask import Blueprint, current_app, g, jsonify, redirect, render_template, request, url_for

import database as db
import karnataka
import stock
from validators import AVAILABILITY, BLOOD_GROUPS, COMPATIBLE_DONORS, clean, normalize_city

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    stats = db.query(
        """
        SELECT
          (SELECT COUNT(*) FROM donors d JOIN users u ON u.id = d.user_id WHERE u.is_active = 1) AS donors,
          (SELECT COUNT(*) FROM donors d JOIN users u ON u.id = d.user_id
             WHERE u.is_active = 1 AND d.availability = 'Available')                         AS available,
          (SELECT COUNT(DISTINCT d.city) FROM donors d JOIN users u ON u.id = d.user_id
             WHERE u.is_active = 1)                                                         AS cities,
          (SELECT COUNT(*) FROM blood_requests WHERE status = 'Fulfilled')                   AS connections
        """,
        one=True,
    )
    stats["blood_groups"] = len(BLOOD_GROUPS)
    return render_template("index.html", stats=stats)


def _read_filters(args):
    blood_group = clean(args.get("blood_group")).upper()
    city = karnataka.canonical_city(normalize_city(args.get("city"))[:60])
    availability = clean(args.get("availability")).title()
    compatible = args.get("compatible") in ("1", "on", "true")
    return {
        "blood_group": blood_group if blood_group in BLOOD_GROUPS else "",
        "city": city if city in karnataka.MYSURU_TOWNS else "",  # Mysuru district only
        "availability": availability if availability in AVAILABILITY else "",
        "compatible": compatible,
    }


def search_donors(filters):
    """Query MySQL for donors matching the filters. Contact details are only
    returned to logged-in users AND only for donors who consented to sharing."""
    sql = [
        "SELECT d.id, d.full_name, d.blood_group, d.city, d.availability, d.share_contact,",
        "       d.phone, u.email, d.is_test_data, d.total_donations, d.updated_at",
        "FROM donors d JOIN users u ON u.id = d.user_id",
        "WHERE u.is_active = 1",
        "AND d.city IN (" + ", ".join(["%s"] * len(karnataka.MYSURU_TOWNS)) + ")",  # service area
    ]
    params = list(karnataka.MYSURU_TOWNS)
    groups = []
    if filters["blood_group"]:
        groups = list(COMPATIBLE_DONORS[filters["blood_group"]]) if filters["compatible"] else [filters["blood_group"]]
        sql.append("AND d.blood_group IN (" + ", ".join(["%s"] * len(groups)) + ")")
        params.extend(groups)
    if filters["city"]:
        sql.append("AND d.city = %s")
        params.append(filters["city"])
    if filters["availability"]:
        sql.append("AND d.availability = %s")
        params.append(filters["availability"])
    sql.append("ORDER BY (d.blood_group = %s) DESC, (d.availability = 'Available') DESC, d.updated_at DESC")
    params.append(filters["blood_group"] or "")
    sql.append("LIMIT %s")
    params.append(current_app.config["SEARCH_RESULT_LIMIT"])

    rows = db.query("\n".join(sql), params)
    authorized = g.get("user") is not None
    donors = []
    for r in rows:
        visible = authorized and bool(r["share_contact"])
        donors.append({
            "id": r["id"],
            "full_name": r["full_name"],
            "blood_group": r["blood_group"],
            "city": r["city"],
            "availability": r["availability"],
            "is_test_data": bool(r["is_test_data"]),
            "total_donations": r["total_donations"],
            "contact_visible": visible,
            "contact_consent": bool(r["share_contact"]),
            "phone": r["phone"] if visible else None,
            "email": r["email"] if visible else None,
        })
    return donors, groups


def _shortage_alert(filters):
    """Federated-learning shortage alert for the searched blood group (or None)."""
    if not filters["blood_group"]:
        return None
    from routes.forecast import shortage_alert
    return shortage_alert(filters["blood_group"])


@main_bp.route("/search")
def search():
    filters = _read_filters(request.args)
    searched = True  # show all donors by default; filters narrow the list
    donors, groups = search_donors(filters)
    return render_template(
        "search.html", filters=filters, donors=donors, searched=searched,
        groups=groups, cities=karnataka.MYSURU_TOWNS, alert=_shortage_alert(filters),
    )


@main_bp.route("/search/results")
def search_results():
    """HTML fragment used by the AJAX search (same template as server render)."""
    filters = _read_filters(request.args)
    donors, groups = search_donors(filters)
    return render_template("results.html", donors=donors, filters=filters, searched=True, groups=groups,
                           alert=_shortage_alert(filters))


@main_bp.route("/api/donors")
def api_donors():
    filters = _read_filters(request.args)
    donors, groups = search_donors(filters)
    return jsonify({"count": len(donors), "filters": filters, "matched_groups": groups, "donors": donors})


@main_bp.route("/mysuru")
def hospital_map():
    """Map of Mysuru hospitals, with live donor counts for the Mysuru district."""
    district = karnataka.district_for_city("Mysuru")
    towns = {district["hq"], *district["towns"]}
    towns |= {alias for alias, city in karnataka.CITY_ALIASES.items() if city in towns}
    rows = db.query(
        """SELECT d.city, d.blood_group, d.availability, COUNT(*) AS n
           FROM donors d JOIN users u ON u.id = d.user_id
           WHERE u.is_active = 1
           GROUP BY d.city, d.blood_group, d.availability"""
    )
    groups = {bg: {"total": 0, "available": 0} for bg in BLOOD_GROUPS}
    for r in rows:
        if r["city"] in towns:
            groups[r["blood_group"]]["total"] += r["n"]
            if r["availability"] == "Available":
                groups[r["blood_group"]]["available"] += r["n"]

    units = stock.by_hospital()
    checkins = stock.last_checkins()
    hospitals = [
        {**h, "units": units.get(h["name"], 0),
         "confirmed": (checkins[h["name"]]["last_confirmed"].strftime("%d %b %Y, %H:%M")
                       if h["name"] in checkins else None),
         "maps_url": "https://www.google.com/maps/search/?api=1&query="
                          + quote_plus(f"{h['name']}, {h['area']}, Mysuru")}
        for h in karnataka.MYSURU_HOSPITALS
    ]
    totals = {
        "hospitals": len(hospitals),
        "government": sum(h["type"] == "Government" for h in hospitals),
        "private": sum(h["type"] == "Private" for h in hospitals),
        "donors": sum(g["total"] for g in groups.values()),
        "available": sum(g["available"] for g in groups.values()),
    }
    return render_template("hospital_map.html", hospitals=hospitals, groups=groups, totals=totals)


@main_bp.route("/karnataka")
def karnataka_map():
    """Old address of the map page - the map is now restricted to Mysuru."""
    return redirect(url_for("main.hospital_map"), code=301)


@main_bp.route("/health")
def health():
    """Health check for the AWS Application Load Balancer target group."""
    try:
        db.scalar("SELECT 1")
        return jsonify(status="ok", database="ok"), 200
    except Exception:  # noqa: BLE001
        return jsonify(status="degraded", database="unreachable"), 503
