# 🩸 Online Blood Donor Finder

**Domain:** Cloud Computing – Design and Deployment of a Scalable Web Application on Cloud
**SDG alignment:** SDG 11 – Sustainable Cities and Communities

A responsive, secure, cloud-ready web platform that connects people who need blood with registered
voluntary donors in their city. Users search donors by **blood group**, **city** and **availability**;
donors manage their own profile and privacy; administrators monitor the platform and review
**emergency blood requests**.

> The application runs locally with MySQL. It is designed and documented for AWS
> (EC2 + RDS + ALB + Auto Scaling) – see [`deployment/aws_deployment_guide.md`](deployment/aws_deployment_guide.md).
> It has **not** been deployed to AWS as part of this code.

---

## ✨ Features

| Area | What it does |
|------|--------------|
| **Home page** | Hero, live database statistics (donors, blood groups, cities, fulfilled requests), How it works, Why choose us, SDG 11 section, clearly-labelled *sample* testimonials, footer with medical disclaimer |
| **Donor registration** | Name, age (18–65), gender, blood group, phone, email, city, password + confirm, availability, contact-sharing consent. Client + server validation, duplicate-email prevention, hashed passwords (Werkzeug scrypt) |
| **Find donors** | Filters for blood group, city (prefix match), availability, and optional *compatible groups*. AJAX search with loading skeleton, clear-filters button, "no results" state. Results are real MySQL rows |
| **Privacy** | Phone/email only appear for **logged-in users** and only for donors who **consented** (`share_contact = 1`). Hidden contacts are never sent to the browser |
| **Login / sessions** | Email + password, constant-time failure path, session regeneration on login, 2-hour session expiry, HttpOnly + SameSite cookies, POST-only logout |
| **Donor dashboard** | Profile overview, edit personal info, one-click availability toggle, record donations, next-donation guidance (90-day interval, labelled *guidance only*), matching open emergency requests, change password, delete account |
| **Admin dashboard** | KPIs, blood-group distribution chart, city-wise statistics, recent registrations, donor table with search/filter/pagination, edit & delete donors, enable/disable/delete user accounts, review emergency requests (Unverified → Verified / Fulfilled / Rejected) |
| **Emergency requests** | Patient, blood group, hospital, city, contact, required date, urgency, notes + consent. Always shown as **"User-submitted · Unverified"** until an admin reviews them, with a clear disclaimer that nothing is medically confirmed |
| **Security** | CSRF tokens on every form (Flask-WTF), parameterised SQL everywhere, RBAC decorators, strict Content-Security-Policy, X-Frame-Options, secrets only in environment variables, MySQL CHECK/FK/UNIQUE constraints |
| **Cloud readiness** | Stateless app tier, `/health` endpoint for ALB, `ProxyFix` support, environment-based config, Gunicorn + Nginx + systemd files, EC2 user-data script for Auto Scaling |

---

## 🤖 Federated learning: AI shortage forecast

Three hospitals train one shared blood-demand model **without sharing their data**. Only model weights go to the cloud server, which combines them with Federated Averaging (FedAvg). The forecast powers the **AI Forecast** page (`/forecast`) and shortage alerts in donor search.

```bash
flask --app app fl-train        # train (30 rounds); add --dp-noise 0.05 for differential privacy
```

The full explanation, results and viva notes are in **[FEDERATED_LEARNING.md](FEDERATED_LEARNING.md)**.

## 🔎 Transparent, real-time donation log

Portals such as e-RaktKosh show figures that blood banks update, often only once a day. Here every action is recorded the moment it happens.

- **Donations:** a donor records the date, the hospital, and who the blood was for (an emergency request or the blood bank). The donor is set to *Unavailable* automatically. The donation stays *Pending* until an admin, acting for the hospital or blood bank, verifies or rejects it (**Admin → Donations**).
- **Live page (`/live`):** available donors per blood group, open requests, today's donations and the public activity feed, refreshed every 5 seconds.
- **Tamper-evident audit log:** logins, donations, verifications, requests and admin actions go into `activity_log`. Each entry stores the SHA-256 hash of the entry before it, so editing or deleting history breaks the chain. The live page and **Admin → Audit log** check this on every load.
- **Privacy:** the public feed uses donor IDs such as `D-0007` and patient initials. Logins are visible only to the donor (**Dashboard → Donations → My activity log**) and to admins.

## 🩸 Blood units, donor finders and login history

- **Units donated:** each verified donation adds **1 unit** of blood to stock at the hospital where it was given. Donors see their total on the dashboard.
- **Units left:** every unit is a row in `blood_units` and expires after 35 days. Admins can add existing hospital stock and **issue units to an emergency request**, nearest-expiry first (**Admin → Blood stock**). Units left appear live on `/live`, on the Mysuru map and in the shortage forecast.
- **Donor finders:** people looking for blood register at `/register/finder` to see consenting donors' contacts and track their requests.
- **Login history:** every login, logout and failed login by donors, finders and admins goes into `login_history` (**Admin → Logins**). Each user also sees their own.
- **Units per request:** each emergency request records *units needed*. Units received are counted from verified donations plus units issued from stock, and the request is marked **Fulfilled** automatically when it has enough.
- **Hospital blood-bank logins:** the admin creates them under **Admin → Hospitals**. Staff update or confirm their stock per blood group, verify donations made at their hospital and issue units to requests there. The public map shows when each hospital last confirmed its stock.
- **Excel export:** **Admin → Export to Excel**, or `flask --app app export-xlsx`. It has 12 sheets (summary, stock, requests, donations, units, donors, finders, hospital staff, stock updates, logins, activity log). No password hashes are included, but it does contain personal data.
- **SQL views** for MySQL Workbench: `v_donor_units`, `v_blood_stock`, `v_blood_stock_by_group`, `v_login_history`, `v_request_units` and `v_hospital_last_checkin`. Ready-made queries are in [database/reports.sql](database/reports.sql).

## 🧱 Tech stack

* **Frontend:** HTML5, CSS3 (custom design system, no framework), vanilla JavaScript
* **Backend:** Python 3.10+ · Flask 3 · Flask-WTF (CSRF) · Werkzeug password hashing
* **Database:** MySQL 8.0 (PyMySQL driver) – Amazon RDS compatible
* **Cloud (documented):** Amazon EC2, Amazon RDS, Application Load Balancer, Auto Scaling, Security Groups, SSM Parameter Store
* **Version control:** Git + GitHub

---

## 📁 Project structure

```
Online-Blood-Donor-Finder/
├── app.py                  # Application factory, security headers, error pages, CLI (init-db)
├── config.py               # Development / Production / Testing config from environment
├── database.py             # MySQL connection-per-request, query helpers, schema initialisation
├── validators.py           # Server-side validation + blood compatibility reference
├── auth_utils.py           # Session login/logout, login_required / admin_required (RBAC)
├── routes/
│   ├── main.py             # Home, donor search page, AJAX results, JSON API, /health
│   ├── auth.py             # Register, login, logout
│   ├── donor.py            # Donor dashboard actions
│   ├── admin.py            # Admin dashboard + management actions
│   └── emergency.py        # Emergency blood requests
├── templates/
│   ├── base.html  _macros.html  _icons.html
│   ├── index.html  register.html  login.html  search.html  results.html
│   ├── dashboard.html  admin.html  admin_edit.html  emergency.html  error.html
├── static/
│   ├── css/style.css
│   ├── js/script.js
│   └── images/favicon.svg
├── database/
│   ├── schema.sql          # Complete CREATE DATABASE / CREATE TABLE script
│   └── sample_data.sql     # Clearly labelled TEST data (16 donors, 3 requests)
├── deployment/
│   ├── aws_deployment_guide.md
│   ├── requirements_deployment.txt
│   ├── ec2_user_data.sh  gunicorn.service  nginx.conf
├── tests/                  # pytest: unit + integration tests (separate test database)
├── requirements.txt
├── .env.example
└── README.md
```

---

## 🗄️ Database design (`blood_donor_finder`)

```
users (1) ──── (0..1) donors           users.id ← donors.user_id   ON DELETE CASCADE
users (1) ──── (0..1) admin            users.id ← admin.user_id    ON DELETE CASCADE
users (1) ──── (0..*) blood_requests   users.id ← blood_requests.submitted_by  ON DELETE SET NULL
admin (1) ──── (0..*) blood_requests   admin.id ← blood_requests.verified_by   ON DELETE SET NULL
```

| Table | Key columns | Constraints & indexes |
|-------|-------------|-----------------------|
| `users` | id, email, password_hash, role (`donor`/`admin`), is_active, last_login_at | PK, UNIQUE(email), CHECK(email format), INDEX(role) |
| `donors` | user_id, full_name, age, gender, blood_group, phone, city, availability, share_contact, last_donation_date, total_donations, is_test_data | PK, FK→users, UNIQUE(user_id), CHECK(age 18–65), CHECK(phone regex), ENUMs, **INDEX(blood_group, city, availability)**, INDEX(city), INDEX(created_at) |
| `admin` | user_id, full_name | PK, FK→users, UNIQUE(user_id) |
| `blood_requests` | patient_name, blood_group, hospital_name, city, contact_number, required_date, urgency, additional_info, status, submitted_by, verified_by, verified_at | PK, FK→users, FK→admin, CHECK(phone regex), INDEX(status, required_date), INDEX(blood_group, city) |

The full script is in [`database/schema.sql`](database/schema.sql).

---

## 🚀 Run it locally in VS Code (Windows / macOS / Linux)

### Prerequisites
* **Python 3.10+** – `python --version`
* **MySQL Server 8.0** running locally (MySQL Installer on Windows) and its root password
* **VS Code** with the *Python* extension

### 1. Open the folder
`File → Open Folder… → Online-Blood-Donor-Finder`, then open a terminal: `` Ctrl+` ``.

### 2. Create a virtual environment and install dependencies
```powershell
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```
VS Code: `Ctrl+Shift+P → Python: Select Interpreter → venv`.

### 3. Configure environment variables
```powershell
copy .env.example .env           # macOS/Linux: cp .env.example .env
```
Edit `.env` and set at least:
```
SECRET_KEY=<random string>                 # python -c "import secrets; print(secrets.token_hex(32))"
DB_USER=root
DB_PASSWORD=<your MySQL password>
ADMIN_EMAIL=admin@blooddonorfinder.local
ADMIN_PASSWORD=<choose an admin password, 8+ chars with a letter and a number>
```

### 4. Create the database, tables, admin and sample data
```powershell
flask --app app init-db --seed
```
* `--seed` loads **16 fictional test donors** (all flagged *Test data* in the UI; password `Donor@123`) and 3 sample emergency requests.
* Leave out `--seed` for an empty database.
* `--drop` recreates the database from scratch (asks for confirmation – deletes all data).
* Alternative: run `database/schema.sql` (and `sample_data.sql`) in MySQL Workbench, then `flask --app app init-db` to create the admin.

### 5. Start the server
```powershell
python app.py
```
Open **http://127.0.0.1:5000**. (Or press **F5** in VS Code and pick *Run Blood Donor Finder (Flask)*.)

### 6. Demo accounts
| Role | Email | Password |
|------|-------|----------|
| Admin | value of `ADMIN_EMAIL` | value of `ADMIN_PASSWORD` |
| Test donor | `test.donor01@example.com` … `test.donor16@example.com` | `Donor@123` |

### 7. Run the tests
```powershell
python -m pytest -v
```
Integration tests create and then drop a separate database (`blood_donor_finder_test`), so your demo data is untouched. They are skipped automatically if MySQL is unreachable.

---

## 🧭 Suggested demo flow (evaluation)

1. **Home** – show live stats, SDG 11 section, responsive layout (resize the browser / phone view).
2. **Find Donors** – search *O+* in *Bengaluru*; toggle *Include compatible groups*; try a city with no donors → "No donors found". Note contacts are hidden.
3. **Register** a new donor – trigger validation errors, then succeed; try the same email again → duplicate prevented.
4. **Login** as that donor → dashboard: toggle availability, edit profile, record a donation.
5. Search again while logged in – consenting donors now show **Call / Email** buttons.
6. **Emergency** – submit a request → it appears as *User-submitted · Unverified*.
7. **Login as admin** – KPIs, blood-group chart, city stats; verify the request, mark another fulfilled (watch *Successful Connections* on the home page), edit/delete a donor, disable a user.
8. Show `/health` and explain the AWS architecture from the deployment guide.

---

## 🏗️ Architecture

```
Browser ──HTTPS──► [ALB] ──► [EC2: Nginx → Gunicorn → Flask]  ×N (Auto Scaling)
                                     │  parameterised SQL (PyMySQL)
                                     ▼
                              [Amazon RDS MySQL]
```

* **Presentation:** Jinja2 templates + CSS design system + vanilla JS (validation, AJAX search, animations).
* **Application:** Flask blueprints (`main`, `auth`, `donor`, `admin`, `emergency`), validation module, RBAC decorators.
* **Data:** MySQL with constraints and composite indexes; one connection per request, closed on teardown.
* **Scalability:** no server-side session storage, so instances are interchangeable behind a load balancer; all configuration via environment variables (12-factor style); `/health` for load-balancer checks.

## 🔐 Security summary

* Passwords hashed with Werkzeug (scrypt), never stored or logged in plain text.
* All SQL uses `%s` placeholders – user input is never concatenated (LIKE wildcards are escaped too).
* CSRF protection on every POST form; logout and all destructive actions are POST-only with confirmation dialogs.
* Role-based access control: `@donor_required`, `@admin_required`; the account is re-validated on every request so disabled users are logged out immediately.
* Session cookie: HttpOnly, SameSite=Lax, Secure in production, 2-hour lifetime, regenerated on login.
* Security headers: CSP (no inline scripts), X-Frame-Options DENY, nosniff, Referrer-Policy, Permissions-Policy.
* Secrets come from `.env` / AWS Parameter Store – `.env` is git-ignored.

## ⚠️ Disclaimer

This is an educational project. It helps people connect but does **not** provide medical advice,
verify medical need, or confirm blood availability or donor suitability. Donor eligibility and
blood compatibility must always be confirmed by a licensed blood bank or hospital.
Sample donors, requests and testimonials are fictional test data.
