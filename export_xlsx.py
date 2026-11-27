"""Export the whole log to one Excel workbook (one sheet per table).

Sheets: Summary (formulas over the other sheets), Stock by group, Stock by
component, Stock by hospital, Requests, Donations, Blood units, Donors, Finders, Hospital staff,
Stock updates, Logins, Activity log.

Used by Admin -> "Export to Excel" and by `flask --app app export-xlsx`.
Password hashes are never exported. The file contains personal data
(names, phones, emails) - keep it private.
"""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import database as db
import stock
from validators import BLOOD_GROUPS

FONT = "Arial"
HEADER_FILL = PatternFill("solid", start_color="B91C2E")
HEADER_FONT = Font(name=FONT, bold=True, color="FFFFFF")
BODY_FONT = Font(name=FONT, size=10)
TITLE_FONT = Font(name=FONT, size=14, bold=True, color="8F1626")
TOTAL_FONT = Font(name=FONT, size=10, bold=True)
THIN = Side(style="thin", color="E9D6DB")
DATE_FMT = "dd-mmm-yyyy"
DATETIME_FMT = "dd-mmm-yyyy hh:mm"


# --------------------------------------------------------------------------- data
def _sheets():
    """(sheet name, column headers, rows) for every data sheet, straight from MySQL."""
    summary = stock.summary()
    by_group = [(bg, s["available"], s["expiring"], s["issued"], s["expired"]) for bg, s in summary.items()]
    checkins = stock.last_checkins()
    hospitals = db.query("SELECT * FROM v_blood_stock ORDER BY hospital_name, blood_group, component")

    def q(sql):
        return [tuple(r.values()) for r in db.query(sql)]

    return [
        ("Stock by group", ["Blood group", "Units available", "Expiring within 7 days", "Units issued",
                            "Expired (not yet discarded)"], by_group),
        ("Stock by component", ["Component", "Shelf life (days)", *BLOOD_GROUPS, "Total"],
         [(c, stock.COMPONENTS[c], *[row[bg] for bg in BLOOD_GROUPS], sum(row.values()))
          for c, row in stock.matrix().items()]),
        ("Stock by hospital", ["Hospital", "Blood group", "Component", "Units available", "Expiring within 7 days", "Units issued",
                               "Expired", "Discarded", "Stock last confirmed", "Confirmed by"],
         [(h["hospital_name"], h["blood_group"], h["component"], h["units_available"], h["expiring_in_7_days"], h["units_issued"],
           h["units_expired"], h["units_discarded"],
           checkins.get(h["hospital_name"], {}).get("last_confirmed"),
           checkins.get(h["hospital_name"], {}).get("confirmed_by")) for h in hospitals]),
        ("Requests", ["Request ID", "Patient", "Blood group", "Component", "Hospital", "Town", "Urgency", "Needed by", "Status",
                      "Units needed", "Units from donations", "Units from stock", "Units received",
                      "Units still needed", "Units awaiting verification"],
         q("""SELECT request_id, patient_name, blood_group, component, hospital_name, city, urgency, required_date, status,
                     units_needed, units_from_donations, units_from_stock, units_received, units_still_needed,
                     units_pending_verification FROM v_request_units ORDER BY request_id""")),
        ("Donations", ["Donation ID", "Donor ID", "Donor name", "Blood group", "Units", "Donation date", "Hospital",
                       "For request", "Patient", "Status", "Verified by", "Verified at", "Recorded at"],
         q("""SELECT dn.id, dn.donor_code, d.full_name, dn.blood_group, dn.units, dn.donation_date, dn.hospital_name,
                     dn.request_id, r.patient_name, dn.status, dn.verified_by_name, dn.verified_at, dn.created_at
              FROM donations dn LEFT JOIN donors d ON d.id = dn.donor_id
              LEFT JOIN blood_requests r ON r.id = dn.request_id ORDER BY dn.id""")),
        ("Blood units", ["Unit", "Blood group", "Component", "Hospital", "Source", "From donation", "Collected on", "Expires on",
                         "Status", "Issued to request", "Issued at"],
         q("""SELECT CONCAT('U-', LPAD(id, 5, '0')), blood_group, component, hospital_name, source, donation_id, collected_on,
                     expires_on,
                     CASE WHEN status = 'Available' AND expires_on < CURDATE() THEN 'Expired' ELSE status END,
                     issued_request_id, issued_at FROM blood_units ORDER BY id""")),
        ("Donors", ["Donor ID", "Name", "Blood group", "Town", "Email", "Phone", "Availability", "Donations logged",
                    "Units donated", "Units verified", "Last donation", "Registered"],
         q("""SELECT v.donor_code, v.full_name, v.blood_group, v.city, v.email, d.phone, d.availability,
                     v.donations_logged, v.units_recorded, v.units_verified, v.last_donation, d.created_at
              FROM v_donor_units v JOIN donors d ON d.id = v.donor_id ORDER BY v.donor_id""")),
        ("Finders", ["Name", "Town", "Email", "Phone", "Registered", "Last login"],
         q("""SELECT f.full_name, f.city, u.email, f.phone, u.created_at, u.last_login_at
              FROM finders f JOIN users u ON u.id = f.user_id ORDER BY f.id""")),
        ("Hospital staff", ["Hospital", "Staff name", "Email", "Phone", "Active", "Last login", "Created"],
         q("""SELECT s.hospital_name, s.staff_name, u.email, s.phone, IF(u.is_active, 'Yes', 'No'),
                     u.last_login_at, s.created_at
              FROM hospital_staff s JOIN users u ON u.id = s.user_id ORDER BY s.hospital_name""")),
        ("Camps", ["Date", "Title", "Organiser", "Venue", "Town", "Starts", "Ends", "Contact", "Donors registered"],
         q("""SELECT c.camp_date, c.title, c.organiser, c.venue, c.town, TIME_FORMAT(c.start_time, '%%H:%%i'),
                     TIME_FORMAT(c.end_time, '%%H:%%i'), c.contact,
                     (SELECT COUNT(*) FROM camp_registrations r WHERE r.camp_id = c.id)
              FROM donation_camps c ORDER BY c.camp_date""")),
        ("Stock updates", ["Time", "Hospital", "Confirmed by", "Total units", "Changes"],
         q("""SELECT created_at, hospital_name, confirmed_by, units_total, changes FROM stock_checkins ORDER BY id""")),
        ("Logins", ["Time", "Event", "Role", "Name", "Hospital", "Email", "IP address", "Browser"],
         q("""SELECT created_at, event, role, full_name, hospital_name, email, ip_address, user_agent
              FROM v_login_history ORDER BY id""")),
        ("Activity log", ["Entry", "Time", "Event", "By (role)", "Details", "Public", "Fingerprint (SHA-256)"],
         q("""SELECT id, created_at, event_type, actor_role, summary, IF(is_public, 'Yes', 'No'), entry_hash
              FROM activity_log ORDER BY id""")),
    ]


# --------------------------------------------------------------------------- writing
def _write_table(ws, headers, rows, start_row=1):
    for c, h in enumerate(headers, 1):
        cell = ws.cell(row=start_row, column=c, value=h)
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    widths = [len(h) + 2 for h in headers]
    for r, row in enumerate(rows, start_row + 1):
        for c, value in enumerate(row, 1):
            if isinstance(value, Decimal):          # MySQL SUM() returns DECIMAL
                value = int(value) if value == value.to_integral_value() else float(value)
            cell = ws.cell(row=r, column=c, value=value)
            cell.font = BODY_FONT
            cell.border = Border(bottom=THIN)
            if isinstance(value, datetime):
                cell.number_format = DATETIME_FMT
            elif isinstance(value, date):
                cell.number_format = DATE_FMT
            shown = 17 if isinstance(value, (date, datetime)) else len(str(value)) if value is not None else 0
            widths[c - 1] = max(widths[c - 1], min(shown + 2, 60))
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = w
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    last = start_row + max(len(rows), 1)
    ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(headers))}{last}"
    ws.row_dimensions[start_row].height = 30


def _col(headers, name):
    """Whole-column reference for a header, e.g. 'Requests'!$H:$H."""
    return get_column_letter(headers.index(name) + 1)


def build_workbook():
    """Return the workbook as a BytesIO ready to send or save."""
    sheets = _sheets()
    wb = Workbook()
    summary_ws = wb.active
    summary_ws.title = "Summary"
    headers = {}
    for name, cols, rows in sheets:
        ws = wb.create_sheet(name)
        _write_table(ws, cols, rows)
        headers[name] = (cols, len(rows))

    # total row on "Stock by group" (formulas, so it updates if figures are edited)
    sg = wb["Stock by group"]
    total_row = len(sheets[0][2]) + 2
    sg.cell(row=total_row, column=1, value="Total").font = TOTAL_FONT
    for c in range(2, 6):
        letter = get_column_letter(c)
        cell = sg.cell(row=total_row, column=c, value=f"=SUM({letter}2:{letter}{total_row - 1})")
        cell.font = TOTAL_FONT
        cell.border = Border(top=Side(style="thin", color="8F1626"))

    def ref(sheet, header):
        letter = _col(headers[sheet][0], header)
        return f"'{sheet}'!${letter}:${letter}"

    def count_rows(sheet):
        return f"=COUNTA({ref(sheet, headers[sheet][0][0])})-1"

    s = summary_ws
    s["A1"] = "Online Blood Donor Finder · Mysuru - database log"
    s["A1"].font = TITLE_FONT
    s["A2"] = "Generated"
    s["B2"] = datetime.now().replace(microsecond=0)
    s["B2"].number_format = DATETIME_FMT
    s["A3"] = "Figures below are formulas over the other sheets. Excel recalculates them when the file opens."
    s["A3"].font = Font(name=FONT, size=9, italic=True, color="7D7177")

    req, don, logins = "Requests", "Donations", "Logins"
    metrics = [
        ("People", None),
        ("Registered donors", count_rows("Donors")),
        ("Donor finders", count_rows("Finders")),
        ("Hospital staff logins", count_rows("Hospital staff")),
        ("Blood units", None),
        ("Units of blood in stock now", f"='Stock by group'!B{total_row}"),
        ("Units expiring within 7 days", f"='Stock by group'!C{total_row}"),
        ("Units issued to patients / requests", f"='Stock by group'!D{total_row}"),
        ("Donations recorded", count_rows(don)),
        ("Units donated (not rejected)", f'=SUMIFS({ref(don, "Units")},{ref(don, "Status")},"<>Rejected")'),
        ("Units donated and verified", f'=SUMIFS({ref(don, "Units")},{ref(don, "Status")},"Verified")'),
        ("Donations awaiting verification", f'=COUNTIFS({ref(don, "Status")},"Pending")'),
        ("Emergency requests", None),
        ("Requests in total", count_rows(req)),
        ("Open requests", f'=COUNTIFS({ref(req, "Status")},"Unverified")+COUNTIFS({ref(req, "Status")},"Verified")'),
        ("Fulfilled requests", f'=COUNTIFS({ref(req, "Status")},"Fulfilled")'),
        ("Units still needed by open requests",
         f'=SUMIFS({ref(req, "Units still needed")},{ref(req, "Status")},"Unverified")'
         f'+SUMIFS({ref(req, "Units still needed")},{ref(req, "Status")},"Verified")'),
        ("Logins & activity", None),
        ("Logins", f'=COUNTIFS({ref(logins, "Event")},"login")'),
        ("Logouts", f'=COUNTIFS({ref(logins, "Event")},"logout")'),
        ("Failed login attempts", f'=COUNTIFS({ref(logins, "Event")},"failed_login")'),
        ("Activity-log entries", count_rows("Activity log")),
    ]
    row = 5
    for label, formula in metrics:
        if formula is None:
            row += 1 if row > 5 else 0
            cell = s.cell(row=row, column=1, value=label)
            cell.font, cell.fill = HEADER_FONT, HEADER_FILL
            s.cell(row=row, column=2).fill = HEADER_FILL
        else:
            s.cell(row=row, column=1, value=label).font = BODY_FONT
            cell = s.cell(row=row, column=2, value=formula)
            cell.font = TOTAL_FONT
            cell.number_format = "#,##0"
        row += 1
    s.column_dimensions["A"].width = 42
    s.column_dimensions["B"].width = 22
    s.freeze_panes = "A5"
    note = s.cell(row=row + 1, column=1,
                  value="1 unit ≈ 350-450 ml of whole blood; units expire 35 days after collection. "
                        "Contains personal data - keep this file private.")
    note.font = Font(name=FONT, size=9, italic=True, color="7D7177")

    wb.calculation.fullCalcOnLoad = True    # Excel computes the Summary formulas on open
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    return out


def filename():
    return f"blood_donor_finder_log_{datetime.now():%Y%m%d_%H%M}.xlsx"


def build_single_sheet(name):
    """One data-log sheet (e.g. 'Activity log') as its own formatted Excel file.
    Returns (BytesIO, filename) or None if the sheet name is unknown."""
    for sheet_name, cols, rows in _sheets():
        if sheet_name == name:
            wb = Workbook()
            ws = wb.active
            ws.title = sheet_name[:31]
            _write_table(ws, cols, rows)
            out = BytesIO()
            wb.save(out)
            out.seek(0)
            slug = sheet_name.lower().replace(" ", "_")
            return out, f"{slug}_{datetime.now():%Y%m%d_%H%M}.xlsx"
    return None
