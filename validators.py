"""
Server-side input validation. Client-side checks in static/js/script.js are a
convenience only – everything is re-validated here before touching MySQL.
Each validator returns (clean_data, errors) where errors maps field -> message.
"""
import re
from datetime import date, datetime, timedelta

from karnataka import MYSURU_TOWNS, canonical_city

SERVICE_AREA_ERROR = "We currently serve Mysuru district only. Choose a town from the list."

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
GENDERS = ("Male", "Female", "Other")
AVAILABILITY = ("Available", "Unavailable")
URGENCY_LEVELS = ("Critical", "High", "Moderate")
REQUEST_STATUSES = ("Unverified", "Verified", "Fulfilled", "Rejected")

# General red-cell compatibility reference (recipient -> compatible donor groups).
# Informational only: final cross-matching is always done by a blood bank.
COMPATIBLE_DONORS = {
    "O-": ("O-",),
    "O+": ("O+", "O-"),
    "A-": ("A-", "O-"),
    "A+": ("A+", "A-", "O+", "O-"),
    "B-": ("B-", "O-"),
    "B+": ("B+", "B-", "O+", "O-"),
    "AB-": ("AB-", "A-", "B-", "O-"),
    "AB+": BLOOD_GROUPS,
}

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,99}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9]{10,14}$")
CITY_RE = re.compile(r"^[A-Za-z][A-Za-z .\-]{1,59}$")
HOSPITAL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .,&'()\-/]{1,149}$")

MIN_AGE, MAX_AGE = 18, 65
DONATION_GAP_DAYS = 90  # common whole-blood guideline; shown as guidance only
MAX_UNITS_PER_REQUEST = 20
BLOOD_COMPONENTS = ("Whole Blood", "Packed Red Blood Cells", "Platelets", "Fresh Frozen Plasma", "Cryoprecipitate")
# 1 unit = a standard whole-blood donation; 2 = a double red-cell (apheresis) donation
DONATION_UNIT_CHOICES = (1, 2)


def clean(value):
    return (value or "").strip()


def normalize_city(value):
    return " ".join(clean(value).split()).title()


def normalize_phone(value):
    return re.sub(r"[\s\-()]", "", clean(value))


def normalize_email(value):
    return clean(value).lower()


def validate_password(password, confirm=None):
    errors = {}
    if not password:
        errors["password"] = "Password is required."
    elif len(password) < 8:
        errors["password"] = "Password must be at least 8 characters."
    elif len(password) > 128:
        errors["password"] = "Password must be at most 128 characters."
    elif not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        errors["password"] = "Password must contain at least one letter and one number."
    if confirm is not None and "password" not in errors and password != confirm:
        errors["confirm_password"] = "Passwords do not match."
    return errors


def validate_donor_form(form, *, require_password=True, require_email=True):
    data, errors = {}, {}

    data["full_name"] = " ".join(clean(form.get("full_name")).split())
    if not data["full_name"]:
        errors["full_name"] = "Full name is required."
    elif not NAME_RE.match(data["full_name"]):
        errors["full_name"] = "Use 2-100 letters (spaces, dots, apostrophes and hyphens allowed)."

    age_raw = clean(form.get("age"))
    try:
        data["age"] = int(age_raw)
        if not MIN_AGE <= data["age"] <= MAX_AGE:
            errors["age"] = f"Donors must be between {MIN_AGE} and {MAX_AGE} years old."
    except ValueError:
        errors["age"] = "Enter a valid age."

    data["gender"] = clean(form.get("gender"))
    if data["gender"] not in GENDERS:
        errors["gender"] = "Select a gender."

    data["blood_group"] = clean(form.get("blood_group")).upper()
    if data["blood_group"] not in BLOOD_GROUPS:
        errors["blood_group"] = "Select a valid blood group."

    data["phone"] = normalize_phone(form.get("phone"))
    if not PHONE_RE.match(data["phone"]):
        errors["phone"] = "Enter a valid phone number (10-14 digits, optional +)."

    if require_email:
        data["email"] = normalize_email(form.get("email"))
        if not data["email"]:
            errors["email"] = "Email address is required."
        elif len(data["email"]) > 120 or not EMAIL_RE.match(data["email"]):
            errors["email"] = "Enter a valid email address."

    data["city"] = canonical_city(normalize_city(form.get("city")))
    if not CITY_RE.match(data["city"]):
        errors["city"] = "Enter a valid city name (letters only)."
    elif data["city"] not in MYSURU_TOWNS:
        errors["city"] = SERVICE_AREA_ERROR

    data["availability"] = clean(form.get("availability")) or "Available"
    if data["availability"] not in AVAILABILITY:
        errors["availability"] = "Select your availability."

    data["share_contact"] = 1 if form.get("share_contact") in ("1", "on", "yes", "true") else 0

    if require_password:
        data["password"] = form.get("password") or ""
        errors.update(validate_password(data["password"], form.get("confirm_password") or ""))

    return data, errors


def validate_finder_form(form):
    """Registration form for a donor finder (someone looking for blood)."""
    data, errors = {}, {}
    data["full_name"] = " ".join(clean(form.get("full_name")).split())
    if not NAME_RE.match(data["full_name"]):
        errors["full_name"] = "Use 2-100 letters (spaces, dots, apostrophes and hyphens allowed)."
    data["phone"] = normalize_phone(form.get("phone"))
    if not PHONE_RE.match(data["phone"]):
        errors["phone"] = "Enter a valid phone number (10-14 digits, optional +)."
    data["email"] = normalize_email(form.get("email"))
    if not data["email"] or len(data["email"]) > 120 or not EMAIL_RE.match(data["email"]):
        errors["email"] = "Enter a valid email address."
    data["city"] = canonical_city(normalize_city(form.get("city")))
    if data["city"] not in MYSURU_TOWNS:
        errors["city"] = SERVICE_AREA_ERROR
    data["password"] = form.get("password") or ""
    errors.update(validate_password(data["password"], form.get("confirm_password") or ""))
    return data, errors


def validate_request_form(form, today=None):
    today = today or date.today()
    data, errors = {}, {}

    data["patient_name"] = " ".join(clean(form.get("patient_name")).split())
    if not NAME_RE.match(data["patient_name"]):
        errors["patient_name"] = "Enter the patient's name (2-100 letters)."

    data["blood_group"] = clean(form.get("blood_group")).upper()
    if data["blood_group"] not in BLOOD_GROUPS:
        errors["blood_group"] = "Select the required blood group."

    data["hospital_name"] = " ".join(clean(form.get("hospital_name")).split())
    if not HOSPITAL_RE.match(data["hospital_name"]):
        errors["hospital_name"] = "Enter a valid hospital name."

    data["city"] = canonical_city(normalize_city(form.get("city")))
    if not CITY_RE.match(data["city"]):
        errors["city"] = "Enter a valid city name."
    elif data["city"] not in MYSURU_TOWNS:
        errors["city"] = SERVICE_AREA_ERROR

    data["contact_number"] = normalize_phone(form.get("contact_number"))
    if not PHONE_RE.match(data["contact_number"]):
        errors["contact_number"] = "Enter a valid contact number (10-14 digits)."

    raw_date = clean(form.get("required_date"))
    try:
        data["required_date"] = datetime.strptime(raw_date, "%Y-%m-%d").date()
        if data["required_date"] < today:
            errors["required_date"] = "Required date cannot be in the past."
        elif data["required_date"] > today + timedelta(days=90):
            errors["required_date"] = "Required date must be within the next 90 days."
    except ValueError:
        errors["required_date"] = "Select a valid date."

    data["urgency"] = clean(form.get("urgency"))
    if data["urgency"] not in URGENCY_LEVELS:
        errors["urgency"] = "Select an urgency level."

    data["component"] = clean(form.get("component")) or "Whole Blood"
    if data["component"] not in BLOOD_COMPONENTS:
        errors["component"] = "Select a blood component."

    units = clean(form.get("units_needed")) or "1"
    data["units_needed"] = int(units) if units.isdigit() else 0
    if not 1 <= data["units_needed"] <= MAX_UNITS_PER_REQUEST:
        errors["units_needed"] = f"Units needed must be between 1 and {MAX_UNITS_PER_REQUEST}."

    data["additional_info"] = clean(form.get("additional_info"))[:500] or None

    if form.get("consent") not in ("1", "on", "yes", "true"):
        errors["consent"] = "Please confirm the details and consent to display the contact number."

    return data, errors


def validate_donation_date(raw, today=None):
    today = today or date.today()
    try:
        value = datetime.strptime(clean(raw), "%Y-%m-%d").date()
    except ValueError:
        return None, "Select a valid donation date."
    if value > today:
        return None, "Donation date cannot be in the future."
    if value < today - timedelta(days=365 * 5):
        return None, "Donation date is too far in the past."
    return value, None


def next_eligible_date(last_donation):
    if not last_donation:
        return None
    return last_donation + timedelta(days=DONATION_GAP_DAYS)
