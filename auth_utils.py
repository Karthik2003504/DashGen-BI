from functools import wraps

from flask import flash, g, redirect, session, url_for

from models import User


def get_current_user():
    """Return the logged-in User for this request, or None. Cached on `g`."""
    if "user_id" not in session:
        return None
    if not hasattr(g, "_current_user"):
        g._current_user = User.query.get(session["user_id"])
    return g._current_user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not get_current_user():
            flash("Please log in to continue.", "error")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def profile_required(view):
    """Redirect to the profile setup form if the user hasn't completed it yet."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if user and not user.profile_completed:
            return redirect(url_for("auth.profile_setup"))
        return view(*args, **kwargs)

    return wrapped


def hoster_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_hoster"):
            flash("Hoster login required.", "error")
            return redirect(url_for("hoster.hoster_login"))
        return view(*args, **kwargs)

    return wrapped
