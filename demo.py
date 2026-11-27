"""Demo data for presentations - clearly flagged and removable.

`flask --app app seed-demo`  loads blood-bank logins and stock for Mysuru hospitals.
`flask --app app clear-demo` removes every demo row again.

All stock rows carry is_demo = 1 and the public pages show a "demo data" notice
while any exist, so the figures are never mistaken for real hospital stock.
"""
import secrets
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

import audit
import database as db
import karnataka
import stock

DEMO_DOMAIN = "demo.local"

# Blood-bank logins created for the demo (hospital -> staff name)
STAFF = {
    "K.R. Hospital (Mysore Medical College)": "Demo Staff KR",
    "JSS Hospital": "Demo Staff JSS",
    "Apollo BGS Hospitals": "Demo Staff Apollo",
    "Sri Jayadeva Institute of Cardiovascular Sciences, Mysuru": "Demo Staff Jayadeva",
}

# hospital -> component -> {blood group: units}. Roughly mirrors typical group frequencies.
STOCK = {
    "K.R. Hospital (Mysore Medical College)": {
        "Whole Blood": {"O+": 14, "B+": 11, "A+": 8, "AB+": 3, "O-": 1, "B-": 1},
        "Packed Red Blood Cells": {"O+": 22, "B+": 18, "A+": 12, "AB+": 4, "O-": 2, "A-": 1, "B-": 1},
        "Platelets": {"O+": 4, "B+": 3, "A+": 2},
        "Fresh Frozen Plasma": {"AB+": 6, "O+": 10, "B+": 8, "A+": 6, "AB-": 1},
    },
    "JSS Hospital": {
        "Whole Blood": {"O+": 9, "B+": 7, "A+": 5, "AB+": 2},
        "Packed Red Blood Cells": {"O+": 15, "B+": 12, "A+": 9, "AB+": 3, "O-": 1, "A-": 1},
        "Platelets": {"B+": 2, "O+": 3},
        "Fresh Frozen Plasma": {"O+": 7, "B+": 5, "A+": 4, "AB+": 3},
        "Cryoprecipitate": {"O+": 3, "A+": 2},
    },
    "Apollo BGS Hospitals": {
        "Packed Red Blood Cells": {"O+": 8, "B+": 6, "A+": 5, "AB+": 2, "B-": 1},
        "Platelets": {"O+": 2, "A+": 1},
        "Fresh Frozen Plasma": {"O+": 4, "B+": 3, "AB+": 2},
    },
    "Sri Jayadeva Institute of Cardiovascular Sciences, Mysuru": {
        "Packed Red Blood Cells": {"O+": 10, "B+": 8, "A+": 6, "AB+": 2, "O-": 1},
        "Fresh Frozen Plasma": {"O+": 6, "B+": 4, "A+": 4, "AB+": 3},
        "Platelets": {"O+": 3, "B+": 2},
    },
    "Rotary Mysore Chandrakala Hospital Blood Centre": {
        "Whole Blood": {"O+": 6, "B+": 5, "A+": 4, "AB+": 1},
        "Packed Red Blood Cells": {"O+": 9, "B+": 7, "A+": 5, "AB+": 2, "A-": 1},
        "Fresh Frozen Plasma": {"O+": 5, "B+": 4, "A+": 3},
    },
    "Vikram Hospital": {
        "Packed Red Blood Cells": {"O+": 4, "B+": 3, "A+": 2},
    },
}

# Units close to expiry, to demonstrate the wastage alert + transfer suggestion.
EXPIRING = [("JSS Hospital", "O-", "Whole Blood", 2, 33)]   # collected 33 days ago -> 2 days left

# Upcoming camps: (days from today, title, organiser, venue, start, end)
CAMPS = [
    (3, "Voluntary Blood Donation Camp", "K.R. Hospital (Mysore Medical College)", "Mysore Medical College campus", "09:00", "14:00"),
    (6, "Students' Blood Donation Drive", "JSS Hospital", "JSS Science & Technology University, Manasagangotri", "10:00", "15:00"),
    (10, "Heart Day Donation Camp", "Sri Jayadeva Institute of Cardiovascular Sciences, Mysuru", "Jayadeva Institute, KRS Road", "09:30", "13:30"),
    (14, "Rotary Community Blood Camp", "Rotary Mysore Chandrakala Hospital Blood Centre", "Kalidasa Road, Jayalakshmipuram", "08:30", "13:00"),
]

# Hours since each hospital "last confirmed" its stock (shows the freshness badges).
CONFIRMED_HOURS_AGO = {
    "K.R. Hospital (Mysore Medical College)": 0, "JSS Hospital": 2, "Apollo BGS Hospitals": 5,
    "Sri Jayadeva Institute of Cardiovascular Sciences, Mysuru": 20,
    "Rotary Mysore Chandrakala Hospital Blood Centre": 50, "Vikram Hospital": 96,
}


def _slug(name):
    return "".join(ch for ch in name.lower() if ch.isalnum())[:20]


def seed():
    """Load the demo. Returns {"logins": [(hospital, email, password)], "units": n}."""
    clear(quiet=True)
    logins, units = [], 0
    with db.transaction() as cur:
        for hospital, staff_name in STAFF.items():
            email = f"bloodbank.{_slug(hospital)}@{DEMO_DOMAIN}"
            password = "Demo" + secrets.token_hex(3) + "7"
            cur.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'hospital')",
                        (email, generate_password_hash(password)))
            cur.execute("INSERT INTO hospital_staff (user_id, hospital_name, staff_name, phone) VALUES (%s, %s, %s, %s)",
                        (cur.lastrowid, hospital, staff_name, "9000000000"))
            logins.append((hospital, email, password))

        for hospital, components in STOCK.items():
            for component, levels in components.items():
                shelf = stock.COMPONENTS[component]
                for i, (bg, n) in enumerate(levels.items()):
                    # spread collection dates so expiry dates differ realistically
                    age = min((i * 3) % max(shelf - 2, 1), shelf - 2)
                    stock.add_units(cur, bg, hospital, n, date.today() - timedelta(days=age), "Stock entry",
                                    component=component, is_demo=True)
                    units += n
        for hospital, bg, component, n, age in EXPIRING:
            stock.add_units(cur, bg, hospital, n, date.today() - timedelta(days=age), "Stock entry",
                            component=component, is_demo=True)
            units += n

        for hospital, hours in CONFIRMED_HOURS_AGO.items():
            cur.execute(f"""SELECT COUNT(*) AS n FROM blood_units WHERE hospital_name = %s
                            AND status = 'Available' AND expires_on >= CURDATE()""", (hospital,))
            total = cur.fetchone()["n"]
            cur.execute(
                """INSERT INTO stock_checkins (hospital_name, user_id, confirmed_by, units_total, changes, is_demo,
                                               created_at)
                   VALUES (%s, NULL, %s, %s, 'Demo stock loaded', 1, NOW() - INTERVAL %s HOUR)""",
                (hospital, f"{STAFF.get(hospital, 'Demo Staff')} ({hospital})", total, hours))
    with db.transaction() as cur:
        for offset, title, organiser, venue, start, end in CAMPS:
            cur.execute(
                """INSERT INTO donation_camps (title, organiser, venue, town, camp_date, start_time, end_time,
                                               contact, is_demo)
                   VALUES (%s, %s, %s, 'Mysuru', CURDATE() + INTERVAL %s DAY, %s, %s, %s, 1)""",
                (title, organiser, venue, offset, start, end, (karnataka.hospital(organiser) or {}).get("phone")))
    audit.log_event("demo.loaded", f"Demonstration stock loaded: {units} units across {len(STOCK)} Mysuru hospitals",
                    public=True, subject="demo", actor={"id": None, "role": "admin"})
    return {"logins": logins, "units": units}


def clear(quiet=False):
    """Remove every demo unit, check-in and demo hospital login."""
    with db.transaction() as cur:
        cur.execute("DELETE FROM blood_units WHERE is_demo = 1")
        units = cur.rowcount
        cur.execute("DELETE FROM stock_checkins WHERE is_demo = 1")
        cur.execute("DELETE FROM donation_camps WHERE is_demo = 1")
        cur.execute("DELETE FROM users WHERE role = 'hospital' AND email LIKE %s", (f"%@{DEMO_DOMAIN}",))
    if not quiet and units:
        audit.log_event("demo.cleared", f"Demonstration stock removed ({units} units)", public=True,
                        subject="demo", actor={"id": None, "role": "admin"})
    return units
