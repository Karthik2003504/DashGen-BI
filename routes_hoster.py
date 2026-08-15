import hmac

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from auth_utils import hoster_required
from models import User
from security import validate_csrf

hoster_bp = Blueprint("hoster", __name__, url_prefix="/hoster")


@hoster_bp.route("/login", methods=["GET", "POST"])
def hoster_login():
    if session.get("is_hoster"):
        return redirect(url_for("hoster.hoster_dashboard"))

    if request.method == "POST":
        if not validate_csrf(request.form.get("csrf_token")):
            flash("Your session expired. Please try again.", "error")
            return redirect(url_for("hoster.hoster_login"))

        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        expected_email = current_app.config["HOSTER_EMAIL"].strip().lower()
        expected_password = current_app.config["HOSTER_PASSWORD"]

        email_ok = hmac.compare_digest(email, expected_email)
        password_ok = hmac.compare_digest(password, expected_password)

        if email_ok and password_ok:
            session.clear()
            session["is_hoster"] = True
            flash("Welcome back.", "success")
            return redirect(url_for("hoster.hoster_dashboard"))

        flash("Invalid hoster credentials.", "error")

    return render_template("hoster_login.html")


@hoster_bp.route("/logout")
def hoster_logout():
    session.clear()
    flash("Hoster logged out.", "success")
    return redirect(url_for("hoster.hoster_login"))


@hoster_bp.route("/dashboard")
@hoster_required
def hoster_dashboard():
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template("hoster_dashboard.html", users=users)
