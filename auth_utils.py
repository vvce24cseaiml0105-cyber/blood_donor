"""Session handling and role-based access control helpers."""
from functools import wraps

from flask import abort, flash, g, redirect, request, session, url_for

import database as db


def load_current_user():
    """Attach the logged-in user (or None) to `g.user` for this request.

    The session cookie only carries the user id + role; the account is
    re-checked against MySQL on every request, so deactivating or deleting
    a user takes effect immediately on every app server.
    """
    g.user = None
    user_id = session.get("user_id")
    if not user_id:
        return
    user = db.query(
        """SELECT u.id, u.email, u.role, u.is_active, COALESCE(a.is_owner, 0) AS is_owner
           FROM users u LEFT JOIN admin a ON a.user_id = u.id WHERE u.id = %s""", (user_id,), one=True
    )
    if user and user["is_active"]:
        g.user = user
    else:
        session.clear()


def login_user(user):
    session.clear()  # prevent session fixation
    session.permanent = True
    session["user_id"] = user["id"]
    session["role"] = user["role"]


def logout_user():
    session.clear()


def _safe_next(target):
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Please log in to continue.", "info")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


admin_required = role_required("admin")


def owner_required(view):
    """Only the owner account (top-level admin) - e.g. for managing other admins."""
    @wraps(view)
    @admin_required
    def wrapped(*args, **kwargs):
        if not g.user.get("is_owner"):
            abort(403)
        return view(*args, **kwargs)

    return wrapped
donor_required = role_required("donor")
safe_next = _safe_next
