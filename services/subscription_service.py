from datetime import datetime, timedelta, timezone
import json
import re
from urllib.parse import urlencode

from extensions import db
from models import FeatureUsage, PaymentTransaction, SubscriptionPlan, UserSubscription


DEFAULT_PLANS = [
    {
        "code": "free",
        "name": "Free",
        "price": 0,
        "billing_interval": "forever",
        "duration_days": 0,
        "features": [
            "Basic dashboard & progress tracking",
            "Up to 3 subjects",
            "2 free tries per Pro feature (AI Chat, Quiz, Planner, PDF Reports, Syllabus Import)",
            "Notes, To-Do & Focus Mode",
            "Upgrade anytime via UPI for unlimited access",
        ],
    },
    {
        "code": "monthly",
        "name": "Monthly Premium",
        "price": 120,
        "billing_interval": "month",
        "duration_days": 30,
        "features": [
            "Unlimited subjects & topics",
            "Unlimited AI Assistant (Rushda, Priyanka, Deepika, Deepali)",
            "Unlimited AI Quizzes & Weak Topic Analysis",
            "Unlimited AI Study Plan Generator",
            "Unlimited PDF Reports & Smart Syllabus Import",
            "Priority Support & Full Analytics",
        ],
    },
    {
        "code": "yearly",
        "name": "Yearly Premium",
        "price": 600,
        "billing_interval": "year",
        "duration_days": 365,
        "features": [
            "Everything in Monthly Premium",
            "Save ₹840/year (just ₹50/month)",
            "Unlimited AI Quizzes & 4 AI Mentors",
            "Unlimited PDF Reports & UPI Receipts",
            "Advanced Insights & Weak-Topic Revision",
            "Early Access to New Features",
        ],
    },
]

FREE_MAX_SUBJECTS = 3
FREE_FEATURE_TRY_LIMIT = 2
FREE_DAILY_AI_QUIZZES = FREE_FEATURE_TRY_LIMIT

PRO_FEATURES = {
    "ai_chat": "AI Assistant Chat",
    "ai_quiz": "AI Quiz Generator",
    "ai_planner": "AI Study Plan Generator",
    "pdf_report": "PDF Study Reports",
    "syllabus_import": "Smart Syllabus AI Import",
    "exam_pack": "AI Exam Pack (PDF/PYQ)",
}


def utcnow():
    return datetime.now(timezone.utc)


def _as_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def ensure_default_plans():
    changed = False
    for spec in DEFAULT_PLANS:
        plan = SubscriptionPlan.query.filter_by(code=spec["code"]).first()
        encoded_features = json.dumps(spec["features"])
        if not plan:
            plan = SubscriptionPlan(
                code=spec["code"],
                name=spec["name"],
                price=spec["price"],
                billing_interval=spec["billing_interval"],
                duration_days=spec["duration_days"],
                features_json=encoded_features,
                is_active=True,
            )
            db.session.add(plan)
            changed = True
        else:
            if (
                plan.price != spec["price"]
                or plan.duration_days != spec["duration_days"]
                or plan.billing_interval != spec["billing_interval"]
                or plan.name != spec["name"]
                or plan.features_json != encoded_features
            ):
                plan.name = spec["name"]
                plan.price = spec["price"]
                plan.billing_interval = spec["billing_interval"]
                plan.duration_days = spec["duration_days"]
                plan.features_json = encoded_features
                changed = True
    if changed:
        db.session.commit()


def get_feature_usage_status(user_id, feature_key, is_premium=None):
    """Return current usage and remaining free tries for a Pro feature."""
    if is_premium is None:
        is_premium = get_user_subscription_state(user_id)["is_premium"]
    label = PRO_FEATURES.get(feature_key, feature_key.replace("_", " ").title())
    if is_premium:
        return {
            "feature_key": feature_key,
            "label": label,
            "is_premium": True,
            "used": 0,
            "limit": None,
            "remaining": None,
            "exhausted": False,
        }
    row = FeatureUsage.query.filter_by(user_id=user_id, feature_key=feature_key).first()
    used = row.usage_count if row else 0
    remaining = max(0, FREE_FEATURE_TRY_LIMIT - used)
    return {
        "feature_key": feature_key,
        "label": label,
        "is_premium": False,
        "used": used,
        "limit": FREE_FEATURE_TRY_LIMIT,
        "remaining": remaining,
        "exhausted": used >= FREE_FEATURE_TRY_LIMIT,
    }


def get_feature_limits_summary(user_id, is_premium=None):
    """Return usage summary dictionary for all Pro features (used by templates)."""
    if is_premium is None:
        is_premium = get_user_subscription_state(user_id)["is_premium"]
    if is_premium:
        return {
            key: {
                "feature_key": key,
                "label": label,
                "is_premium": True,
                "used": 0,
                "limit": None,
                "remaining": None,
                "exhausted": False,
            }
            for key, label in PRO_FEATURES.items()
        }
    rows = FeatureUsage.query.filter_by(user_id=user_id).all()
    counts = {r.feature_key: r.usage_count for r in rows}
    summary = {}
    for key, label in PRO_FEATURES.items():
        used = counts.get(key, 0)
        summary[key] = {
            "feature_key": key,
            "label": label,
            "is_premium": False,
            "used": used,
            "limit": FREE_FEATURE_TRY_LIMIT,
            "remaining": max(0, FREE_FEATURE_TRY_LIMIT - used),
            "exhausted": used >= FREE_FEATURE_TRY_LIMIT,
        }
    return summary


def check_and_consume_feature(user_id, feature_key, label=None):
    """Allow up to FREE_FEATURE_TRY_LIMIT (2) free uses per account; unlimited for Pro."""
    sub_state = get_user_subscription_state(user_id)
    feature_label = label or PRO_FEATURES.get(feature_key, feature_key.replace("_", " ").title())
    if sub_state["is_premium"]:
        return True, None, {
            "feature_key": feature_key,
            "label": feature_label,
            "is_premium": True,
            "used": 0,
            "limit": None,
            "remaining": None,
            "exhausted": False,
        }

    row = FeatureUsage.query.filter_by(user_id=user_id, feature_key=feature_key).first()
    used = row.usage_count if row else 0
    if used >= FREE_FEATURE_TRY_LIMIT:
        status = {
            "feature_key": feature_key,
            "label": feature_label,
            "is_premium": False,
            "used": used,
            "limit": FREE_FEATURE_TRY_LIMIT,
            "remaining": 0,
            "exhausted": True,
        }
        msg = (
            f"You've used your {FREE_FEATURE_TRY_LIMIT} free tries for {feature_label}. "
            "Upgrade to StudySphere Pro for unlimited access!"
        )
        return False, msg, status

    if not row:
        row = FeatureUsage(user_id=user_id, feature_key=feature_key, usage_count=1)
        db.session.add(row)
    else:
        row.usage_count += 1
    db.session.commit()

    new_used = row.usage_count
    status = {
        "feature_key": feature_key,
        "label": feature_label,
        "is_premium": False,
        "used": new_used,
        "limit": FREE_FEATURE_TRY_LIMIT,
        "remaining": max(0, FREE_FEATURE_TRY_LIMIT - new_used),
        "exhausted": new_used >= FREE_FEATURE_TRY_LIMIT,
    }
    return True, None, status


def is_admin_user(config, user):
    from flask import has_request_context, session
    if has_request_context() and session.get("ceo_admin_authenticated"):
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    admin_email = (config.get("ADMIN_EMAIL") or "").strip().lower()
    if admin_email:
        return (user.email or "").strip().lower() == admin_email
    return False


def build_upi_intent(config, plan, note_suffix=""):
    upi_id = (config.get("UPI_ID") or "studysphere@upi").strip()
    payee_name = (config.get("UPI_PAYEE_NAME") or "StudySphere").strip()
    note = f"StudySphere {plan.name}"
    if note_suffix:
        note = f"{note} ({note_suffix})"
    params = urlencode({
        "pa": upi_id,
        "pn": payee_name,
        "am": f"{int(plan.price):.2f}",
        "cu": "INR",
        "tn": note[:60],
    })
    return f"upi://pay?{params}"


def normalize_utr(raw_utr):
    return re.sub(r"[\s\-]+", "", str(raw_utr or "")).upper()


def is_valid_utr(utr):
    cleaned = normalize_utr(utr)
    if not re.fullmatch(r"[A-Z0-9]{12,22}", cleaned):
        return False
    digit_count = sum(ch.isdigit() for ch in cleaned)
    return digit_count >= 10


def get_user_subscription_state(user_id):
    """Return authoritative server-side subscription state, auto-expiring overdue plans."""
    now = utcnow()
    active_sub = (
        UserSubscription.query.filter_by(user_id=user_id, status="ACTIVE")
        .order_by(UserSubscription.expires_at.desc(), UserSubscription.id.desc())
        .first()
    )
    if active_sub and active_sub.expires_at and _as_utc(active_sub.expires_at) <= now:
        active_sub.status = "EXPIRED"
        db.session.commit()
        active_sub = None

    if active_sub and active_sub.plan:
        expires = _as_utc(active_sub.expires_at)
        days_left = max(0, (expires - now).days) if expires else 0
        return {
            "status": "ACTIVE",
            "plan_code": active_sub.plan.code,
            "plan_name": active_sub.plan.name,
            "price": active_sub.plan.price,
            "billing_interval": active_sub.plan.billing_interval,
            "is_premium": active_sub.plan.code in ("monthly", "yearly"),
            "is_yearly": active_sub.plan.code == "yearly",
            "starts_at": _as_utc(active_sub.starts_at),
            "expires_at": expires,
            "days_remaining": days_left,
            "subscription": active_sub,
            "max_subjects": None,
            "daily_ai_quizzes": None,
        }

    latest_sub = (
        UserSubscription.query.filter_by(user_id=user_id)
        .order_by(UserSubscription.id.desc())
        .first()
    )
    display_status = (
        latest_sub.status
        if latest_sub and latest_sub.status in ("EXPIRED", "CANCELLED", "PAYMENT_FAILED", "REFUNDED", "PENDING")
        else "FREE"
    )
    return {
        "status": display_status,
        "plan_code": "free",
        "plan_name": "Free",
        "price": 0,
        "billing_interval": "forever",
        "is_premium": False,
        "is_yearly": False,
        "starts_at": None,
        "expires_at": _as_utc(latest_sub.expires_at) if latest_sub else None,
        "days_remaining": 0,
        "subscription": latest_sub,
        "max_subjects": FREE_MAX_SUBJECTS,
        "daily_ai_quizzes": FREE_DAILY_AI_QUIZZES,
    }


def submit_upi_utr_payment(user, plan, raw_utr, payer_upi=""):
    """Record a UPI payment with UTR number for verification."""
    if not plan or plan.code not in ("monthly", "yearly") or plan.price <= 0:
        return False, "Select a valid paid plan (Monthly or Yearly).", None

    clean_utr = normalize_utr(raw_utr)
    if not is_valid_utr(clean_utr):
        return False, "Please enter a valid 12-digit UPI UTR / Reference number.", None

    duplicate = PaymentTransaction.query.filter_by(gateway_payment_id=clean_utr).first()
    if duplicate:
        return False, "This UTR number has already been submitted.", None

    now = utcnow()
    order_ref = f"SS-UPI-{user.id}-{int(now.timestamp())}"

    sub = UserSubscription(
        user_id=user.id,
        plan_id=plan.id,
        status="PENDING",
        payment_id=clean_utr,
    )
    db.session.add(sub)
    db.session.flush()

    note = f"Payer UPI: {payer_upi.strip()[:80]}" if (payer_upi or "").strip() else "Awaiting UTR verification"
    tx = PaymentTransaction(
        user_id=user.id,
        subscription_id=sub.id,
        gateway="upi",
        gateway_order_id=order_ref,
        gateway_payment_id=clean_utr,
        amount=plan.price,
        currency="INR",
        status="PENDING",
        failure_reason=note,
    )
    db.session.add(tx)
    db.session.commit()
    return True, f"UTR {clean_utr} submitted for {plan.name} (₹{plan.price}). Verification pending.", tx


def verify_upi_transaction(tx_id, approve=True, reason=""):
    """Admin verification: approve and activate plan, or reject invalid UTR."""
    tx = db.session.get(PaymentTransaction, tx_id)
    if not tx:
        return False, "Transaction not found.", None

    if approve:
        if tx.status == "PAID":
            return True, "Transaction already verified.", tx.subscription
        sub = tx.subscription
        plan = sub.plan if sub else SubscriptionPlan.query.filter_by(price=tx.amount).first()
        if not sub or not plan:
            return False, "Associated subscription plan not found.", None

        now = utcnow()
        UserSubscription.query.filter(
            UserSubscription.user_id == tx.user_id,
            UserSubscription.status == "ACTIVE",
            UserSubscription.id != sub.id,
        ).update({"status": "CANCELLED"})

        sub.status = "ACTIVE"
        sub.starts_at = now
        sub.expires_at = now + timedelta(days=plan.duration_days or 30)
        sub.payment_id = tx.gateway_payment_id

        tx.status = "PAID"
        tx.verified_at = now
        tx.failure_reason = ""
        db.session.commit()
        return True, f"UTR {tx.gateway_payment_id} verified! {plan.name} activated until {sub.expires_at.strftime('%d %b %Y')}.", sub

    if tx.status == "PAID":
        return False, "Cannot reject an already verified payment.", tx.subscription

    tx.status = "FAILED"
    tx.failure_reason = (reason or "UTR could not be verified").strip()[:255]
    if tx.subscription and tx.subscription.status == "PENDING":
        tx.subscription.status = "PAYMENT_FAILED"
    db.session.commit()
    return True, f"UTR {tx.gateway_payment_id} marked as rejected.", tx.subscription
