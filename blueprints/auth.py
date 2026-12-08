from datetime import date, timedelta
from urllib.parse import urlsplit

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user, login_required

from common import commit_changes, parse_float, parse_int
from extensions import db
from models import User

bp = Blueprint("auth", __name__)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(name) < 2 or len(name) > 100:
            flash("Name must contain 2–100 characters.", "error")
        elif "@" not in email or len(email) > 255:
            flash("Enter a valid email address.", "error")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
        elif User.query.filter_by(email=email).first():
            flash("An account already exists for that email.", "error")
        else:
            user = User(name=name, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            return redirect(url_for("dashboard.index"))
    return render_template("auth.html", mode="register")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user, remember=request.form.get("remember") == "on")
            today = date.today()
            if user.last_active_date != today:
                user.streak_count = (
                    user.streak_count + 1
                    if user.last_active_date == today - timedelta(days=1) else 1
                )
                user.last_active_date = today
            db.session.commit()
            next_url = request.args.get("next", "")
            parsed_next = urlsplit(next_url)
            if parsed_next.scheme or parsed_next.netloc or not parsed_next.path.startswith("/") or parsed_next.path.startswith("//"):
                next_url = ""
            return redirect(next_url or url_for("dashboard.index"))
        flash("Email or password is incorrect.", "error")
    return render_template("auth.html", mode="login")


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        from common import require_csrf
        require_csrf()
        try:
            current_user.name = request.form.get("name", "").strip()
            current_user.course = request.form.get("course", "").strip()
            current_user.semester = request.form.get("semester", "").strip()
            current_user.daily_study_goal_hours = parse_float(
                request.form.get("daily_study_goal_hours"), "Study goal", 0.5, 16
            )
            current_user.daily_focus_goal_mins = parse_int(
                request.form.get("daily_focus_goal_mins"), "Focus goal", 5, 1440
            )
            if (
                not current_user.name
                or len(current_user.name) > 100
                or not current_user.course
                or len(current_user.course) > 120
                or not current_user.semester
                or len(current_user.semester) > 40
            ):
                raise ValueError("Enter a name (up to 100 characters), course (up to 120) and semester (up to 40).")
            commit_changes()
            flash("Profile updated.", "success")
            return redirect(url_for("auth.profile"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")
    return render_template("profile.html")
