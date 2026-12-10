import os
from datetime import date
from pathlib import Path

from flask import Flask, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from extensions import cache, db, login_manager
from common import csrf_token, require_csrf
from models import User


@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _ensure_schema_columns():
    inspector = inspect(db.engine)
    migrations = {
        "user": [
            ("avatar_data", "TEXT"),
            ("email_login_alerts", "BOOLEAN NOT NULL DEFAULT 1"),
            ("branch", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("college", "VARCHAR(160) NOT NULL DEFAULT ''"),
            ("notifications_enabled", "BOOLEAN NOT NULL DEFAULT 1"),
            ("privacy_hide_email", "BOOLEAN NOT NULL DEFAULT 0"),
            ("preferred_assistant", "VARCHAR(30) NOT NULL DEFAULT 'depali'"),
            ("exam_name", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("next_exam_date", "DATE"),
            ("referral_code", "VARCHAR(20)"),
            ("referred_by_id", "INTEGER"),
            ("referral_bonus_days", "INTEGER NOT NULL DEFAULT 0"),
        ],
        "topic": [
            ("unit_name", "VARCHAR(120) NOT NULL DEFAULT 'Unit 1'"),
        ],
        "payment_transaction": [
            ("coupon_code", "VARCHAR(32) NOT NULL DEFAULT ''"),
            ("discount_amount", "INTEGER NOT NULL DEFAULT 0"),
        ],
        "test_attempt": [
            ("topic_id", "INTEGER"),
            ("topic_name", "VARCHAR(160) NOT NULL DEFAULT ''"),
            ("difficulty", "VARCHAR(20) NOT NULL DEFAULT 'Medium'"),
            ("question_type", "VARCHAR(30) NOT NULL DEFAULT 'Mixed'"),
            ("time_limit_minutes", "INTEGER NOT NULL DEFAULT 10"),
            ("time_spent_seconds", "INTEGER NOT NULL DEFAULT 0"),
            ("ai_feedback", "TEXT NOT NULL DEFAULT ''"),
        ],
    }
    is_pg = db.engine.dialect.name == "postgresql"
    with db.engine.begin() as conn:
        for table, cols in migrations.items():
            if not inspector.has_table(table):
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for col_name, col_def in cols:
                if col_name not in existing:
                    ddl_def = col_def
                    if is_pg:
                        ddl_def = ddl_def.replace("BOOLEAN NOT NULL DEFAULT 1", "BOOLEAN NOT NULL DEFAULT TRUE")
                        ddl_def = ddl_def.replace("BOOLEAN NOT NULL DEFAULT 0", "BOOLEAN NOT NULL DEFAULT FALSE")
                    conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{col_name}" {ddl_def}'))


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.session_protection = "basic"
    cache.init_app(app)

    from blueprints import (
        admin, ai_test, analytics, assistant, auth, calculators, dashboard,
        doubt_snap, exam_pack, flashcards, focus, formulas, leaderboard,
        marks, notes, planner, reports, settings, subscription, syllabus,
    )
    for module in (
        auth, dashboard, marks, planner, syllabus, ai_test, doubt_snap, exam_pack, flashcards,
        leaderboard, calculators, formulas,
        assistant, focus, notes, analytics, reports, subscription, settings, admin,
    ):
        app.register_blueprint(module.bp)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    @app.before_request
    def enforce_csrf():
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            require_csrf()

    @app.context_processor
    def inject_template_values():
        from flask import session as flask_session
        from services.ai_engine import AI_ASSISTANTS, get_assistant_profile
        sub_state = None
        feature_limits = None
        active_assistant = get_assistant_profile("depali")
        admin_flag = bool(flask_session.get("ceo_admin_authenticated"))
        pending_utr_count = 0
        if current_user.is_authenticated:
            from services.subscription_service import (
                get_feature_limits_summary,
                get_user_subscription_state,
            )
            sub_state = get_user_subscription_state(current_user.id)
            feature_limits = get_feature_limits_summary(
                current_user.id,
                is_premium=sub_state["is_premium"],
            )
            active_assistant = get_assistant_profile(getattr(current_user, "preferred_assistant", "depali"))
        if admin_flag:
            from models import PaymentTransaction
            pending_utr_count = PaymentTransaction.query.filter_by(gateway="upi", status="PENDING").count()
        return {
            "csrf_token": csrf_token,
            "current_year": date.today().year,
            "global_sub": sub_state,
            "feature_limits": feature_limits,
            "active_assistant": active_assistant,
            "ai_assistants": AI_ASSISTANTS,
            "is_admin": admin_flag,
            "pending_utr_count": pending_utr_count,
        }

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.get("/manifest.json")
    def pwa_manifest():
        resp = send_from_directory(app.static_folder, "manifest.json", mimetype="application/manifest+json")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.get("/sw.js")
    def pwa_service_worker():
        resp = send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript")
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}, 200

    @app.get("/")
    def home():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard.index"))
        return render_template("landing.html")

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", code=400, message=getattr(error, "description", "Invalid request.")), 400

    with app.app_context():
        db.create_all()
        _ensure_schema_columns()
        from services.subscription_service import ensure_default_plans
        ensure_default_plans()
    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
