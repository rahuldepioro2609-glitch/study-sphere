from io import BytesIO
import json

from flask import Blueprint, abort, current_app, flash, jsonify, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from common import commit_changes
from extensions import db
from models import PaymentTransaction, SubscriptionPlan
from services.subscription_service import (
    activate_verified_payment,
    create_razorpay_order,
    ensure_default_plans,
    get_user_subscription_state,
    is_razorpay_configured,
    process_webhook_event,
)

bp = Blueprint("subscription", __name__, url_prefix="/subscription")


@bp.get("/")
@login_required
def index():
    ensure_default_plans()
    plans = SubscriptionPlan.query.filter_by(is_active=True).order_by(SubscriptionPlan.price.asc()).all()
    plan_cards = []
    for p in plans:
        try:
            feats = json.loads(p.features_json or "[]")
        except ValueError:
            feats = []
        plan_cards.append({
            "id": p.id,
            "code": p.code,
            "name": p.name,
            "price": p.price,
            "billing_interval": p.billing_interval,
            "duration_days": p.duration_days,
            "features": feats,
        })
    sub_state = get_user_subscription_state(current_user.id)
    transactions = (
        PaymentTransaction.query.filter_by(user_id=current_user.id)
        .order_by(PaymentTransaction.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "subscription.html",
        plans=plan_cards,
        sub_state=sub_state,
        transactions=transactions,
        razorpay_configured=is_razorpay_configured(current_app.config),
        razorpay_test_mode=bool(current_app.config.get("RAZORPAY_TEST_MODE", True)),
    )


@bp.post("/create-order")
@login_required
def create_order():
    ensure_default_plans()
    payload = request.get_json(silent=True) or {}
    plan_code = (payload.get("plan_code") or request.form.get("plan_code") or "").strip().lower()
    if plan_code not in ("monthly", "yearly"):
        return jsonify({"error": "Select a valid paid plan (monthly or yearly)."}), 400

    plan = SubscriptionPlan.query.filter_by(code=plan_code, is_active=True).first()
    if not plan:
        return jsonify({"error": "Requested plan is unavailable."}), 404

    try:
        order = create_razorpay_order(current_app.config, current_user, plan)
    except (ValueError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "order": order,
        "prefill": {
            "name": current_user.name,
            "email": current_user.email,
        },
    })


@bp.post("/verify-payment")
@login_required
def verify_payment():
    payload = request.get_json(silent=True) or {}
    order_id = (payload.get("razorpay_order_id") or "").strip()
    payment_id = (payload.get("razorpay_payment_id") or "").strip()
    signature = (payload.get("razorpay_signature") or "").strip()
    if not (order_id and payment_id and signature):
        return jsonify({"error": "Missing payment verification fields."}), 400

    secret = current_app.config.get("RAZORPAY_KEY_SECRET", "")
    ok, message, sub = activate_verified_payment(
        order_id=order_id,
        payment_id=payment_id,
        signature=signature,
        secret=secret,
        user_id=current_user.id,
    )
    if not ok:
        return jsonify({"error": message}), 400

    commit_changes()
    return jsonify({
        "success": True,
        "message": message,
        "status": sub.status if sub else "ACTIVE",
        "expires_at": sub.expires_at.isoformat() if sub and sub.expires_at else None,
    })


@bp.post("/webhook")
def webhook():
    secret = current_app.config.get("RAZORPAY_WEBHOOK_SECRET", "")
    signature = request.headers.get("X-Razorpay-Signature", "")
    ok, message = process_webhook_event(request.get_data(), signature, secret)
    if not ok:
        return jsonify({"error": message}), 400
    return jsonify({"status": "ok", "message": message})


@bp.post("/cancel")
@login_required
def cancel():
    sub_state = get_user_subscription_state(current_user.id)
    sub = sub_state.get("subscription")
    if not sub or sub.status != "ACTIVE":
        flash("No active paid subscription to cancel.", "error")
        return redirect(url_for("subscription.index"))
    sub.status = "CANCELLED"
    commit_changes()
    flash("Your subscription has been cancelled. No automatic renewal charges will occur.", "success")
    return redirect(url_for("subscription.index"))


@bp.get("/invoice/<int:tx_id>.pdf")
@login_required
def download_invoice(tx_id):
    tx = PaymentTransaction.query.filter_by(id=tx_id, user_id=current_user.id).first_or_404()
    if tx.status != "PAID":
        abort(400, description="Invoices are only available for verified paid transactions.")

    plan_name = tx.subscription.plan.name if tx.subscription and tx.subscription.plan else "StudySphere Premium"
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        rightMargin=0.7 * inch, leftMargin=0.7 * inch,
        topMargin=0.7 * inch, bottomMargin=0.7 * inch,
        title=f"StudySphere Invoice #{tx.id}",
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("StudySphere · Payment Receipt", styles["Title"]),
        Spacer(1, 10),
        Paragraph(f"<b>Invoice #:</b> SS-INV-{tx.id:05d}", styles["Normal"]),
        Paragraph(f"<b>Student:</b> {current_user.name} ({current_user.email})", styles["Normal"]),
        Paragraph(f"<b>Payment Date:</b> {(tx.verified_at or tx.created_at).strftime('%d %b %Y, %H:%M UTC')}", styles["Normal"]),
        Paragraph(f"<b>Order ID:</b> {tx.gateway_order_id}", styles["Normal"]),
        Paragraph(f"<b>Payment ID:</b> {tx.gateway_payment_id or '—'}", styles["Normal"]),
        Spacer(1, 16),
    ]
    rows = [
        ["Description", "Billing", "Status", "Amount"],
        [plan_name, tx.gateway.title(), tx.status, f"INR {tx.amount}"],
    ]
    tbl = Table(rows, colWidths=[2.6 * inch, 1.3 * inch, 1.2 * inch, 1.3 * inch])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4f46e5")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
    ]))
    story.extend([
        tbl,
        Spacer(1, 18),
        Paragraph("Thank you for upgrading to StudySphere. This is a computer-generated receipt.", styles["Normal"]),
    ])
    doc.build(story)
    resp = make_response(buffer.getvalue())
    resp.headers["Content-Type"] = "application/pdf"
    resp.headers["Content-Disposition"] = f'attachment; filename="studysphere-invoice-{tx.id}.pdf"'
    return resp
