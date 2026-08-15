import re

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from auth_utils import get_current_user, login_required
from extensions import db
from models import User
from security import hash_password, password_strength_errors, validate_csrf, verify_password

auth_bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@auth_bp.route("/")
def index():
    if get_current_user():
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user():
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        if not validate_csrf(request.form.get("csrf_token")):
            flash("Your session expired. Please try again.", "error")
            return redirect(url_for("auth.register"))

        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""

        errors = []
        if not EMAIL_RE.match(email):
            errors.append("Please enter a valid email address.")
        elif User.query.filter_by(email=email).first():
            errors.append("An account with this email already exists.")

        pw_errors = password_strength_errors(password)
        if pw_errors:
            errors.append("Password needs: " + ", ".join(pw_errors) + ".")
        elif password != confirm:
            errors.append("Passwords do not match.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("register.html", email=email)

        user = User(email=email, password_hash=hash_password(password))
        db.session.add(user)
        db.session.commit()

        session.clear()
        session["user_id"] = user.id
        session["show_welcome"] = True
        flash("Account created! Let's set up your profile.", "success")
        return redirect(url_for("auth.profile_setup"))

    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user():
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        if not validate_csrf(request.form.get("csrf_token")):
            flash("Your session expired. Please try again.", "error")
            return redirect(url_for("auth.login"))

        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter_by(email=email).first()

        if user and verify_password(user.password_hash, password):
            session.clear()
            session["user_id"] = user.id
            session["show_welcome"] = True
            if not user.profile_completed:
                return redirect(url_for("auth.profile_setup"))
            return redirect(url_for("main.dashboard"))

        flash("Invalid email or password.", "error")

    return render_template("login.html")


@auth_bp.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile/setup", methods=["GET", "POST"])
@login_required
def profile_setup():
    user = get_current_user()

    if request.method == "POST":
        if not validate_csrf(request.form.get("csrf_token")):
            flash("Your session expired. Please try again.", "error")
            return redirect(url_for("auth.profile_setup"))

        full_name = (request.form.get("full_name") or "").strip()
        age_raw = (request.form.get("age") or "").strip()
        company_name = (request.form.get("company_name") or "").strip()

        errors = []
        if not full_name:
            errors.append("Please enter your name.")

        age = None
        if not age_raw:
            errors.append("Please enter your age.")
        else:
            try:
                age = int(age_raw)
                if age < 13 or age > 120:
                    errors.append("Please enter a valid age between 13 and 120.")
            except ValueError:
                errors.append("Age must be a whole number.")

        if not company_name:
            errors.append("Please enter your company name.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("profile_setup.html", user=user, form=request.form)

        user.full_name = full_name
        user.age = age
        user.company_name = company_name
        user.profile_completed = True
        db.session.commit()

        flash("Profile saved.", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("profile_setup.html", user=user, form=None)
