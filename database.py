"""
MySQL data-access layer.

* One connection per request, stored on `flask.g` and closed on teardown
  (keeps every app server stateless – safe behind a load balancer).
* Every query uses parameterised placeholders (%s) – user input is never
  concatenated into SQL, which prevents SQL injection.
* Works unchanged against a local MySQL server or Amazon RDS for MySQL.
"""
import os
from contextlib import contextmanager

import pymysql
import pymysql.cursors
from flask import current_app, g
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
SCHEMA_FILE = os.path.join(BASE_DIR, "database", "schema.sql")
SAMPLE_FILE = os.path.join(BASE_DIR, "database", "sample_data.sql")
DEFAULT_DB_NAME = "blood_donor_finder"


def _connect(cfg, with_db=True):
    kwargs = dict(
        host=cfg["DB_HOST"],
        port=int(cfg["DB_PORT"]),
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=5,
    )
    if with_db:
        kwargs["database"] = cfg["DB_NAME"]
    if cfg.get("DB_SOCKET"):  # Cloud SQL unix socket (Cloud Run) instead of host/port
        kwargs.pop("host"); kwargs.pop("port")
        kwargs["unix_socket"] = cfg["DB_SOCKET"]
    if cfg.get("DB_SSL_CA"):
        kwargs["ssl"] = {"ca": cfg["DB_SSL_CA"]}
    return pymysql.connect(**kwargs)


def get_db():
    if "db" not in g:
        g.db = _connect(current_app.config)
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:  # pragma: no cover - best effort
            pass


def query(sql, params=(), one=False):
    """Run a SELECT and return a dict (one=True) or a list of dicts."""
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone() if one else cur.fetchall()


def scalar(sql, params=()):
    row = query(sql, params, one=True)
    return list(row.values())[0] if row else None


def execute(sql, params=()):
    """Run an INSERT/UPDATE/DELETE, commit, and return (lastrowid, rowcount)."""
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            result = (cur.lastrowid, cur.rowcount)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise


@contextmanager
def transaction():
    """Group several statements atomically: commit on success, rollback on error."""
    conn = get_db()
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def like_prefix(text):
    """Escape LIKE wildcards in user input and turn it into a prefix pattern."""
    escaped = text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
    return escaped + "%"


# ---------------------------------------------------------------------------
# Schema management (used by the `flask init-db` CLI command and the tests)
# ---------------------------------------------------------------------------
def _split_sql(script):
    lines = [ln for ln in script.splitlines() if not ln.strip().startswith("--")]
    return [stmt.strip() for stmt in "\n".join(lines).split(";") if stmt.strip()]


def _run_script(cur, path, db_name):
    with open(path, encoding="utf-8") as fh:
        script = fh.read()
    if db_name != DEFAULT_DB_NAME:
        script = script.replace(DEFAULT_DB_NAME, db_name)
    for stmt in _split_sql(script):
        cur.execute(stmt)


def _column_type(cur, db_name, table, column):
    cur.execute("""SELECT COLUMN_TYPE AS t FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s""",
                (db_name, table, column))
    row = cur.fetchone()
    return row["t"] if row else None


def _migrate(cur, db_name):
    """Bring a database created by an older version up to date (safe to run repeatedly).
    CREATE TABLE IF NOT EXISTS adds new tables; changes to existing tables go here."""
    cur.execute(f"USE `{db_name}`")
    cur.execute("SELECT TABLE_NAME AS t FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s", (db_name,))
    tables = {r["t"] for r in cur.fetchall()}
    if "users" not in tables:
        return  # brand-new database: schema.sql creates everything up to date
    role = _column_type(cur, db_name, "users", "role")
    if role and "hospital" not in role:
        cur.execute("ALTER TABLE users MODIFY role ENUM('donor','admin','finder','hospital') NOT NULL DEFAULT 'donor'")
    if "donations" in tables and _column_type(cur, db_name, "donations", "previous_last_donation") is None:
        cur.execute("ALTER TABLE donations ADD COLUMN previous_last_donation DATE NULL AFTER units")
    if "donations" in tables and _column_type(cur, db_name, "donations", "verified_by_user") is None:
        cur.execute("ALTER TABLE donations ADD COLUMN verified_by_user INT UNSIGNED NULL AFTER verified_by, "
                    "ADD COLUMN verified_by_name VARCHAR(150) NULL AFTER verified_by_user")
    if "admin" in tables and _column_type(cur, db_name, "admin", "is_owner") is None:
        cur.execute("ALTER TABLE admin ADD COLUMN is_owner TINYINT(1) NOT NULL DEFAULT 0 AFTER full_name")
    for table in ("blood_units", "stock_checkins"):
        if table in tables and _column_type(cur, db_name, table, "is_demo") is None:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN is_demo TINYINT(1) NOT NULL DEFAULT 0")
    comp = "ENUM('Whole Blood','Packed Red Blood Cells','Platelets','Fresh Frozen Plasma','Cryoprecipitate') NOT NULL DEFAULT 'Whole Blood'"
    if "blood_units" in tables and _column_type(cur, db_name, "blood_units", "component") is None:
        cur.execute(f"ALTER TABLE blood_units ADD COLUMN component {comp} AFTER blood_group")
    if "blood_requests" in tables and _column_type(cur, db_name, "blood_requests", "component") is None:
        cur.execute(f"ALTER TABLE blood_requests ADD COLUMN component {comp} AFTER urgency")
    if "blood_requests" in tables and _column_type(cur, db_name, "blood_requests", "units_needed") is None:
        cur.execute("ALTER TABLE blood_requests ADD COLUMN units_needed TINYINT UNSIGNED NOT NULL DEFAULT 1 AFTER urgency")


def init_db(cfg, seed=False, drop=False):
    """Create the database + tables, the first admin, and optional test data."""
    db_name = cfg["DB_NAME"]
    conn = _connect(cfg, with_db=False)
    try:
        with conn.cursor() as cur:
            if drop:
                cur.execute(f"DROP DATABASE IF EXISTS `{db_name}`")
            # Upgrade existing tables first, so the views in schema.sql find every column.
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            _migrate(cur, db_name)
            _run_script(cur, SCHEMA_FILE, db_name)
            conn.commit()
            created_admin = _ensure_admin(cur, cfg)
            conn.commit()
            if seed:
                _run_script(cur, SAMPLE_FILE, db_name)
                conn.commit()
        return created_admin
    finally:
        conn.close()


def _ensure_admin(cur, cfg):
    email = (cfg.get("ADMIN_EMAIL") or "").strip().lower()
    password = cfg.get("ADMIN_PASSWORD")
    if not email or not password:
        return False
    cur.execute("SELECT id FROM users WHERE email = %s", (email,))
    if cur.fetchone():
        return False
    cur.execute(
        "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'admin')",
        (email, generate_password_hash(password)),
    )
    cur.execute(
        "INSERT INTO admin (user_id, full_name) VALUES (%s, %s)",
        (cur.lastrowid, cfg.get("ADMIN_NAME") or "Administrator"),
    )
    return True


def create_admin(cur, email, password, full_name, is_owner=False):
    """Insert an administrator (or the owner) account. Returns the new user id (caller commits)."""
    cur.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'admin')",
                (email.strip().lower(), generate_password_hash(password)))
    user_id = cur.lastrowid
    cur.execute("INSERT INTO admin (user_id, full_name, is_owner) VALUES (%s, %s, %s)",
                (user_id, full_name, 1 if is_owner else 0))
    return user_id


def init_app(app):
    app.teardown_appcontext(close_db)
