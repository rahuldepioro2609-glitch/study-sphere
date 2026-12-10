import base64
from datetime import date, timedelta
import hmac
from urllib.parse import urlsplit

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user, login_required

from common import commit_changes, parse_float, parse_int
from extensions import db
from models import User
from services.mailer import is_smtp_configured, send_login_email

bp = Blueprint("auth", __name__)

MAX_AVATAR_BYTES = 1_500_000


def _detect_image_mime(raw_bytes):
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    return None


def _client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or request.remote_addr or ""


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    prefill_ref = (request.args.get("ref") or request.form.get("referral_code") or "").strip().upper()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        referral_code = (request.form.get("referral_code") or "").strip().upper()
        if len(name) < 2 or len(name) > 100:
            flash("Name must contain 2–100 characters.", "error")
        elif "@" not in email or len(email) > 255:
            flash("Enter a valid email address.", "error")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
        elif User.query.filter_by(email=email).first():
            flash("An account already exists for that email.", "error")
        else:
            from services.subscription_service import apply_referral_on_signup, ensure_user_referral_code
            user = User(name=name, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            ensure_user_referral_code(user)
            if referral_code:
                ok_ref, msg_ref = apply_referral_on_signup(user, referral_code)
                if msg_ref:
                    flash(msg_ref, "success" if ok_ref else "error")
            login_user(user)
            send_login_email(
                current_app._get_current_object(),
                user.name,
                user.email,
                ip_address=_client_ip(),
                user_agent=request.headers.get("User-Agent", ""),
                is_welcome=True,
            )
            return redirect(url_for("dashboard.index"))
    return render_template("auth.html", mode="register", prefill_ref=prefill_ref)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # Allow CEO Admin login directly from /login as well as /admin/login
        admin_email = (current_app.config.get("ADMIN_EMAIL") or "").strip().lower()
        admin_password = (current_app.config.get("ADMIN_PASSWORD") or "").strip()
        if (
            admin_email
            and admin_password
            and hmac.compare_digest(email, admin_email)
            and hmac.compare_digest(password.strip(), admin_password)
        ):
            session["ceo_admin_authenticated"] = True
            session["ceo_admin_email"] = admin_email
            flash("Welcome back, Admin! Admin dashboard unlocked.", "success")
            return redirect(url_for("admin.index"))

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
            if getattr(user, "email_login_alerts", True):
                send_login_email(
                    current_app._get_current_object(),
                    user.name,
                    user.email,
                    ip_address=_client_ip(),
                    user_agent=request.headers.get("User-Agent", ""),
                    is_welcome=False,
                )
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
            if "email_login_alerts_present" in request.form:
                current_user.email_login_alerts = request.form.get("email_login_alerts") == "on"
            if (
                not current_user.name
                or len(current_user.name) > 100
                or not current_user.course
                or len(current_user.course) > 120
                or not current_user.semester
                or len(current_user.semester) > 40
            ):
                raise ValueError("Enter a name (up to 100 characters), course (up to 120) and semester (up to 40).")

            if request.form.get("remove_avatar") == "1":
                current_user.avatar_data = None

            avatar_file = request.files.get("avatar_file")
            if avatar_file and avatar_file.filename:
                raw_bytes = avatar_file.read(MAX_AVATAR_BYTES + 1)
                if len(raw_bytes) > MAX_AVATAR_BYTES:
                    raise ValueError("Profile photo must be under 1.5 MB.")
                mime = _detect_image_mime(raw_bytes)
                if not mime:
                    raise ValueError("Upload a valid PNG, JPG, WEBP, or GIF image.")
                encoded = base64.b64encode(raw_bytes).decode("ascii")
                current_user.avatar_data = f"data:{mime};base64,{encoded}"

            commit_changes()
            flash("Profile updated.", "success")
            return redirect(url_for("auth.profile"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")
    return render_template("profile.html", smtp_configured=is_smtp_configured(current_app.config))
