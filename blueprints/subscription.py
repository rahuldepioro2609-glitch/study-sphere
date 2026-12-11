from io import BytesIO
import json
from urllib.parse import quote

from flask import Blueprint, abort, current_app, flash, jsonify, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from common import commit_changes
from models import PaymentTransaction, SubscriptionPlan, User
from services.subscription_service import (
    build_upi_intent,
    ensure_default_plans,
    get_referral_summary,
    get_user_subscription_state,
    has_used_trial,
    is_admin_user,
    submit_upi_utr_payment,
    validate_coupon,
    verify_upi_transaction,
)

bp = Blueprint("subscription", __name__, url_prefix="/subscription")


@bp.get("/")
@login_required
def index():
    ensure_default_plans()
    plans = SubscriptionPlan.query.filter_by(is_active=True).order_by(SubscriptionPlan.price.asc()).all()
    plan_cards = []
    upi_plans = {}
    for p in plans:
        try:
            feats = json.loads(p.features_json or "[]")
        except ValueError:
            feats = []
        card = {
            "id": p.id,
            "code": p.code,
            "name": p.name,
            "price": p.price,
            "billing_interval": p.billing_interval,
            "duration_days": p.duration_days,
            "features": feats,
        }
        plan_cards.append(card)
        if p.code in ("trial", "monthly", "yearly"):
            intent = build_upi_intent(current_app.config, p, note_suffix=f"User {current_user.id}")
            qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=220x220&margin=10&data={quote(intent, safe='')}"
            upi_plans[p.code] = {
                "code": p.code,
                "name": p.name,
                "price": p.price,
                "duration_days": p.duration_days,
                "intent": intent,
                "qr_url": qr_url,
            }

    sub_state = get_user_subscription_state(current_user.id)
    transactions = (
        PaymentTransaction.query.filter_by(user_id=current_user.id)
        .order_by(PaymentTransaction.created_at.desc())
        .limit(20)
        .all()
    )
    admin_flag = is_admin_user(current_app.config, current_user)
    pending_verifications = []
    if admin_flag:
        pending_rows = (
            PaymentTransaction.query.filter_by(gateway="upi", status="PENDING")
            .order_by(PaymentTransaction.created_at.asc())
            .limit(50)
            .all()
        )
        user_ids = {row.user_id for row in pending_rows}
        users_map = {u.id: u for u in User.query.filter(User.id.in_(user_ids)).all()} if user_ids else {}
        for row in pending_rows:
            u = users_map.get(row.user_id)
            plan_name = row.subscription.plan.name if row.subscription and row.subscription.plan else "Premium"
            pending_verifications.append({
                "tx": row,
                "user_name": u.name if u else f"User #{row.user_id}",
                "user_email": u.email if u else "",
                "plan_name": plan_name,
            })

    referral_info = get_referral_summary(current_user)
    referral_link = url_for("auth.register", ref=referral_info["code"], _external=True)

    return render_template(
        "subscription.html",
        plans=plan_cards,
        sub_state=sub_state,
        transactions=transactions,
        upi_id=current_app.config.get("UPI_ID", "studysphere@upi"),
        upi_payee_name=current_app.config.get("UPI_PAYEE_NAME", "StudySphere"),
        upi_plans=upi_plans,
        is_admin=admin_flag,
        pending_verifications=pending_verifications,
        referral_info=referral_info,
        referral_link=referral_link,
        trial_used=has_used_trial(current_user.id),
    )


@bp.post("/apply-coupon")
@login_required
def apply_coupon():
    ensure_default_plans()
    payload = request.get_json(silent=True) or {}
    plan_code = (payload.get("plan_code") or request.form.get("plan_code") or "yearly").strip().lower()
    coupon_code = (payload.get("coupon_code") or request.form.get("coupon_code") or "").strip()
    plan = SubscriptionPlan.query.filter_by(code=plan_code, is_active=True).first()
    ok, message, coupon, discount, final_price = validate_coupon(coupon_code, plan)
    if not ok:
        return jsonify({"valid": False, "error": message}), 400
    intent = build_upi_intent(
        current_app.config,
        plan,
        note_suffix=f"User {current_user.id} {coupon.code}",
        amount_override=final_price,
    )
    qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=220x220&margin=10&data={quote(intent, safe='')}"
    return jsonify({
        "valid": True,
        "code": coupon.code,
        "message": message,
        "original_price": plan.price,
        "discount": discount,
        "final_price": final_price,
        "intent": intent,
        "qr_url": qr_url,
    })


@bp.post("/submit-utr")
@login_required
def submit_utr():
    ensure_default_plans()
    payload = request.get_json(silent=True) or {}
    plan_code = (payload.get("plan_code") or request.form.get("plan_code") or "").strip().lower()
    utr_number = (payload.get("utr_number") or request.form.get("utr_number") or "").strip()
    payer_upi = (payload.get("payer_upi") or request.form.get("payer_upi") or "").strip()
    coupon_code = (payload.get("coupon_code") or request.form.get("coupon_code") or "").strip()

    plan = SubscriptionPlan.query.filter_by(code=plan_code, is_active=True).first()
    ok, message, tx = submit_upi_utr_payment(
        current_user, plan, utr_number, payer_upi=payer_upi, coupon_code=coupon_code
    )
    if request.is_json:
        if not ok:
            return jsonify({"error": message}), 400
        return jsonify({
            "success": True,
            "message": message,
            "order_id": tx.gateway_order_id,
            "utr": tx.gateway_payment_id,
            "status": tx.status,
        })

    flash(message, "success" if ok else "error")
    return redirect(url_for("subscription.index"))


@bp.post("/admin/verify/<int:tx_id>")
@login_required
def admin_verify(tx_id):
    if not is_admin_user(current_app.config, current_user):
        abort(403, description="Admin access required to verify UPI UTR payments.")

    action = (request.form.get("action") or "approve").strip().lower()
    reason = (request.form.get("reason") or "").strip()
    ok, message, _ = verify_upi_transaction(tx_id, approve=(action != "reject"), reason=reason)
    if ok:
        commit_changes()
    flash(message, "success" if ok else "error")
    return redirect(url_for("subscription.index"))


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
        Paragraph("StudySphere · UPI Payment Receipt", styles["Title"]),
        Spacer(1, 10),
        Paragraph(f"<b>Invoice #:</b> SS-INV-{tx.id:05d}", styles["Normal"]),
        Paragraph(f"<b>Student:</b> {current_user.name} ({current_user.email})", styles["Normal"]),
        Paragraph(f"<b>Verified Date:</b> {(tx.verified_at or tx.created_at).strftime('%d %b %Y, %H:%M UTC')}", styles["Normal"]),
        Paragraph(f"<b>Order Ref:</b> {tx.gateway_order_id}", styles["Normal"]),
        Paragraph(f"<b>UPI UTR Number:</b> {tx.gateway_payment_id or '—'}", styles["Normal"]),
        Spacer(1, 16),
    ]
    desc_label = plan_name
    if getattr(tx, "coupon_code", ""):
        desc_label = f"{plan_name} (Coupon {tx.coupon_code}: -INR {tx.discount_amount})"
    rows = [
        ["Description", "Payment Mode", "Status", "Amount"],
        [desc_label, "UPI (UTR Verified)", tx.status, f"INR {tx.amount}"],
    ]
    tbl = Table(rows, colWidths=[2.5 * inch, 1.5 * inch, 1.1 * inch, 1.3 * inch])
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
