"""AI blood-shortage forecast powered by federated learning.

The federated model (federated/) predicts next week's blood demand in Mysuru
from three hospitals WITHOUT collecting their records. This blueprint combines
that forecast with the live donor database to show shortage risk per blood group.
"""
from flask import Blueprint, flash, redirect, render_template, url_for

import database as db
import karnataka
import stock
from auth_utils import admin_required
from federated import data as fl_data
from federated.server import load_model, run_federated_training

forecast_bp = Blueprint("forecast", __name__, url_prefix="/forecast")

RISK_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def available_donors_in(city):
    """Live count of available donors per blood group in `city`'s district."""
    district = karnataka.district_for_city(city)
    towns = {city} if not district else {district["hq"], *district["towns"]}
    aliases = {a for a, c in karnataka.CITY_ALIASES.items() if c in towns}
    rows = db.query(
        """SELECT d.city, d.blood_group, COUNT(*) AS n
           FROM donors d JOIN users u ON u.id = d.user_id
           WHERE u.is_active = 1 AND d.availability = 'Available'
           GROUP BY d.city, d.blood_group"""
    )
    counts = {g: 0 for g in fl_data.BLOOD_GROUPS}
    for r in rows:
        if r["city"] in towns or r["city"] in aliases:
            counts[r["blood_group"]] += r["n"]
    return counts


def shortage_table(model):
    """Per blood group: predicted demand (federated model) vs available donors (live DB)."""
    fc = model["forecast"]
    donors = available_donors_in(fc["city"])
    units = stock.by_group()
    table = []
    for g in fl_data.BLOOD_GROUPS:
        f = fc["groups"][g]
        predicted, recent = f["predicted"], f["recent_avg"]
        supply = donors[g] + units[g]          # units already in stock + donors who could give
        coverage = supply / predicted if predicted >= 1 else None
        if coverage is None or coverage >= 0.75:
            risk = "Low"
        elif coverage >= 0.25:
            risk = "Medium"
        else:
            risk = "High"
        change = (predicted / recent - 1) * 100 if recent else 0.0
        table.append({
            "group": g, "predicted": predicted, "recent": recent, "change": change,
            "trend": "Rising" if change > 5 else ("Falling" if change < -5 else "Stable"),
            "donors": donors[g], "units": units[g], "coverage": coverage, "risk": risk,
        })
    return table


def shortage_alert(blood_group):
    """Used by the donor search: an alert for this blood group if risk is High/Medium."""
    model = load_model()
    if not model or blood_group not in fl_data.BLOOD_GROUPS:
        return None
    try:
        row = next(r for r in shortage_table(model) if r["group"] == blood_group)
    except Exception:  # noqa: BLE001 - the alert is optional, never break search
        return None
    if row["risk"] == "Low":
        return None
    return {**row, "city": model["forecast"]["city"], "week_start": model["forecast"]["week_start"]}


def _chart(model, width=640, height=220, pad=36):
    """Pre-compute SVG coordinates for the 'error per round' line chart."""
    hist = model["history"]
    central = model["baselines"]["centralised_mae"]
    values = [h["mae"] for h in hist] + [central]
    lo, hi = min(values) * 0.95, max(values) * 1.05
    span = (hi - lo) or 1

    def x(i):
        return pad + (width - 2 * pad) * (i / max(len(hist) - 1, 1))

    def y(v):
        return height - pad - (height - 2 * pad) * ((v - lo) / span)

    ticks = [lo + span * k / 4 for k in range(5)]
    return {
        "width": width, "height": height, "pad": pad,
        "points": " ".join(f"{x(i):.1f},{y(h['mae']):.1f}" for i, h in enumerate(hist)),
        "last": {"x": x(len(hist) - 1), "y": y(hist[-1]["mae"]), "v": hist[-1]["mae"]},
        "first": {"x": x(0), "y": y(hist[0]["mae"]), "v": hist[0]["mae"]},
        "central_y": y(central), "central": central,
        "yticks": [{"y": y(t), "label": f"{t:.1f}"} for t in ticks],
        "xticks": [{"x": x(i), "label": hist[i]["round"]} for i in range(0, len(hist), max(len(hist) // 6, 1))],
    }


@forecast_bp.route("/")
def forecast():
    model = load_model()
    if not model:
        return render_template("forecast.html", model=None)
    table = sorted(shortage_table(model), key=lambda r: (RISK_ORDER[r["risk"]], -r["predicted"]))
    return render_template("forecast.html", model=model, table=table, chart=_chart(model))


@forecast_bp.route("/train", methods=["POST"])
@admin_required
def train():
    result = run_federated_training(log=lambda _msg: None)
    flash(f"Federated training finished: {result['rounds']} rounds across {len(result['hospitals'])} hospitals, "
          f"validation error {result['final_mae']:.2f} units/week.", "success")
    return redirect(url_for("forecast.forecast"))
