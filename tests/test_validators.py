"""Unit tests for server-side validation (no database needed)."""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from validators import (COMPATIBLE_DONORS, validate_donation_date, validate_donor_form,  # noqa: E402
                        validate_password, validate_request_form)

GOOD = {
    "full_name": "  Riya   Kapoor ", "age": "25", "gender": "Female", "blood_group": "b+",
    "phone": "98765 43210", "email": "Riya@Example.COM", "city": "  mysore ",
    "availability": "Available", "password": "Secret123", "confirm_password": "Secret123", "share_contact": "1",
}


def test_valid_donor_is_normalised():
    data, errors = validate_donor_form(GOOD)
    assert errors == {}
    assert data["full_name"] == "Riya Kapoor"
    assert data["blood_group"] == "B+"
    assert data["phone"] == "9876543210"
    assert data["email"] == "riya@example.com"
    assert data["city"] == "Mysuru"  # old spelling mapped to the official name
    assert data["share_contact"] == 1


def test_invalid_donor_fields_report_errors():
    bad = dict(GOOD, age="16", blood_group="C+", phone="123", email="nope", city="12",
               gender="x", full_name="1", confirm_password="Other123")
    _, errors = validate_donor_form(bad)
    for field in ("age", "blood_group", "phone", "email", "city", "gender", "full_name", "confirm_password"):
        assert field in errors, field


def test_password_rules():
    assert "password" in validate_password("short1")
    assert "password" in validate_password("onlyletters")
    assert "password" in validate_password("12345678")
    assert validate_password("Letters123", "Letters123") == {}
    assert "confirm_password" in validate_password("Letters123", "Letters124")


def test_request_form_dates_and_consent():
    base = {"patient_name": "Test Patient", "blood_group": "O-", "hospital_name": "City Hospital",
            "city": "Mysuru", "contact_number": "+919876543210", "urgency": "Critical", "consent": "1",
            "required_date": date.today().isoformat()}
    assert validate_request_form(base)[1] == {}
    past = dict(base, required_date=(date.today() - timedelta(days=1)).isoformat())
    assert "required_date" in validate_request_form(past)[1]
    assert "consent" in validate_request_form(dict(base, consent=None))[1]


def test_donation_date_cannot_be_future():
    assert validate_donation_date((date.today() + timedelta(days=1)).isoformat())[1]
    assert validate_donation_date(date.today().isoformat())[1] is None


def test_compatibility_table():
    assert COMPATIBLE_DONORS["O-"] == ("O-",)
    assert set(COMPATIBLE_DONORS["AB+"]) == {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}
    assert "O-" in COMPATIBLE_DONORS["A+"]


def test_city_outside_mysuru_district_is_rejected():
    _, errors = validate_donor_form(dict(GOOD, city="Bengaluru"))
    assert "Mysuru district only" in errors["city"]
    data, errors = validate_donor_form(dict(GOOD, city="hunsur"))
    assert "city" not in errors and data["city"] == "Hunsur"
