"""Tamper-evident activity log (transparency).

Every important action - logins, donations, verifications, new emergency
requests, availability changes - is appended to `activity_log`. Each entry
stores the SHA-256 hash of the entry before it:

    entry_hash = sha256(prev_hash | created_at | event | actor | subject | public | summary)

so changing or deleting any past entry breaks every hash after it, and
`verify_chain()` reports exactly where. Public entries are shown live on
/live; private ones (e.g. logins) only to the user concerned and admins.
"""
import hashlib
from datetime import datetime

from flask import g

import database as db

GENESIS = "0" * 64
_LOCK = "bdf_activity_log"


def _hash(prev_hash, created_at, event_type, actor_user_id, subject, is_public, summary):
    payload = "|".join([
        prev_hash, created_at.strftime("%Y-%m-%d %H:%M:%S"), event_type,
        str(actor_user_id or ""), subject or "", "1" if is_public else "0", summary,
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def log_event(event_type, summary, *, public=False, subject=None, actor=None):
    """Append one entry. Call AFTER the action itself has been committed.
    `actor` defaults to the logged-in user (g.user)."""
    actor = actor if actor is not None else g.get("user")
    actor_id = actor["id"] if actor else None
    actor_role = actor["role"] if actor else "public"
    created_at = datetime.now().replace(microsecond=0)
    summary = summary[:255]

    conn = db.get_db()
    with conn.cursor() as cur:
        # A named lock serialises writers so two requests can't chain onto the same entry.
        cur.execute("SELECT GET_LOCK(%s, 5) AS ok", (_LOCK,))
        try:
            cur.execute("SELECT entry_hash FROM activity_log ORDER BY id DESC LIMIT 1")
            last = cur.fetchone()
            prev_hash = last["entry_hash"] if last else GENESIS
            entry_hash = _hash(prev_hash, created_at, event_type, actor_id, subject, public, summary)
            cur.execute(
                """INSERT INTO activity_log (created_at, event_type, actor_user_id, actor_role, subject,
                                             summary, is_public, prev_hash, entry_hash)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (created_at, event_type, actor_id, actor_role, subject, summary,
                 1 if public else 0, prev_hash, entry_hash),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.execute("SELECT RELEASE_LOCK(%s)", (_LOCK,))


def verify_chain():
    """Recompute every hash. Returns {"ok", "entries", "broken_at", "last_hash"}."""
    rows = db.query(
        """SELECT id, created_at, event_type, actor_user_id, subject, summary, is_public,
                  prev_hash, entry_hash FROM activity_log ORDER BY id"""
    )
    prev = GENESIS
    for r in rows:
        expected = _hash(prev, r["created_at"], r["event_type"], r["actor_user_id"],
                         r["subject"], r["is_public"], r["summary"])
        if r["prev_hash"] != prev or r["entry_hash"] != expected:
            return {"ok": False, "entries": len(rows), "broken_at": r["id"], "last_hash": None}
        prev = r["entry_hash"]
    return {"ok": True, "entries": len(rows), "broken_at": None, "last_hash": prev}


def public_feed(after_id=0, limit=30):
    """Newest public entries (only those with id > after_id), newest first."""
    return db.query(
        """SELECT id, created_at, event_type, subject, summary, entry_hash
           FROM activity_log WHERE is_public = 1 AND id > %s
           ORDER BY id DESC LIMIT %s""",
        (after_id, limit),
    )


def user_activity(user_id, limit=30):
    """Everything logged about one user's own actions (public and private)."""
    return db.query(
        """SELECT id, created_at, event_type, summary, is_public
           FROM activity_log WHERE actor_user_id = %s ORDER BY id DESC LIMIT %s""",
        (user_id, limit),
    )


def all_activity(limit=200):
    return db.query(
        """SELECT l.id, l.created_at, l.event_type, l.actor_role, l.subject, l.summary,
                  l.is_public, l.entry_hash, u.email AS actor_email
           FROM activity_log l LEFT JOIN users u ON u.id = l.actor_user_id
           ORDER BY l.id DESC LIMIT %s""",
        (limit,),
    )


# ---- login history ------------------------------------------------------------
def record_login(event, *, user=None, email=None):
    """Write a row to `login_history`: event is 'login', 'logout' or 'failed_login'."""
    from flask import request  # local import: also used outside requests in tests

    db.execute(
        """INSERT INTO login_history (user_id, email, role, event, ip_address, user_agent)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (user["id"] if user else None, (user or {}).get("email") or email or "", user["role"] if user else None,
         event, request.remote_addr, (request.headers.get("User-Agent") or "")[:255]),
    )


def login_history(user_id=None, limit=200):
    if user_id is not None:
        return db.query("""SELECT * FROM login_history WHERE user_id = %s ORDER BY id DESC LIMIT %s""",
                        (user_id, limit))
    return db.query("SELECT * FROM v_login_history ORDER BY id DESC LIMIT %s", (limit,))


# ---- privacy helpers for public summaries -----------------------------------
def donor_code(donor_id):
    """Pseudonymous public ID, e.g. D-0042: lets anyone follow a donor's record without a name."""
    return f"D-{int(donor_id):04d}"


def initials(name):
    parts = [p for p in (name or "").replace(".", " ").split() if p]
    return " ".join(p[0].upper() + "." for p in parts[:3]) or "?"
