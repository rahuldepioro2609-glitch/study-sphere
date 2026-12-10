from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import commit_changes
from extensions import db
from models import Flashcard, Subject
from services.ai_engine import generate_flashcards
from services.subscription_service import check_and_consume_feature, get_feature_usage_status

bp = Blueprint("flashcards", __name__, url_prefix="/flashcards")


@bp.get("/")
@login_required
def index():
    today = date.today()
    subject_filter = request.args.get("subject_id", type=int)
    mode = (request.args.get("filter") or "due").strip().lower()
    if mode not in ("due", "all", "mastered"):
        mode = "due"

    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    subject_map = {s.id: s for s in subjects}

    base_q = Flashcard.query.filter_by(user_id=current_user.id)
    if subject_filter:
        base_q = base_q.filter_by(subject_id=subject_filter)

    all_cards = base_q.order_by(Flashcard.due_date.asc(), Flashcard.id.desc()).all()
    due_cards = [c for c in all_cards if c.due_date <= today]
    mastered_cards = [c for c in all_cards if c.mastery_level == "Mastered"]

    if mode == "due":
        study_queue = due_cards or all_cards[:12]
    elif mode == "mastered":
        study_queue = mastered_cards
    else:
        study_queue = all_cards

    queue_payload = [
        {
            "id": c.id,
            "deck_name": c.deck_name,
            "subject_name": subject_map[c.subject_id].name if c.subject_id in subject_map else "",
            "front": c.front,
            "back": c.back,
            "hint": c.hint,
            "mastery_level": c.mastery_level,
            "review_count": c.review_count,
            "due_date": c.due_date.isoformat(),
            "is_due": c.due_date <= today,
        }
        for c in study_queue
    ]

    total_count = len(all_cards)
    mastered_pct = round((len(mastered_cards) / total_count) * 100) if total_count else 0
    usage = get_feature_usage_status(current_user.id, "flashcards")

    return render_template(
        "flashcards.html",
        subjects=subjects,
        subject_map=subject_map,
        subject_filter=subject_filter,
        mode=mode,
        all_cards=all_cards,
        study_queue=queue_payload,
        kpis={
            "total": total_count,
            "due": len(due_cards),
            "mastered": len(mastered_cards),
            "mastered_pct": mastered_pct,
        },
        usage=usage,
    )


@bp.post("/generate")
@login_required
def generate():
    deck_name = (request.form.get("deck_name") or "").strip()[:120]
    raw_text = (request.form.get("source_text") or "").strip()
    subject_id = request.form.get("subject_id", type=int)
    count = request.form.get("count", type=int) or 6
    count = max(4, min(10, count))

    subject = None
    if subject_id:
        subject = Subject.query.filter_by(id=subject_id, user_id=current_user.id).first()

    if not deck_name and not raw_text and not subject:
        flash("Enter a topic/deck name, select a subject, or paste notes to generate flashcards.", "error")
        return redirect(url_for("flashcards.index"))

    allowed, msg, _status = check_and_consume_feature(
        current_user.id, "flashcards", "AI Flashcards Generator"
    )
    if not allowed:
        flash(msg, "error")
        return redirect(url_for("flashcards.index", upgrade=1))

    final_deck = deck_name or (subject.name if subject else "Quick Revision Deck")
    assistant_key = getattr(current_user, "preferred_assistant", "depali")
    cards_data, source_label = generate_flashcards(
        deck_name=final_deck,
        raw_text=raw_text,
        subject_name=subject.name if subject else "",
        count=count,
        assistant_key=assistant_key,
    )

    today = date.today()
    created = 0
    for item in cards_data:
        db.session.add(Flashcard(
            user_id=current_user.id,
            subject_id=subject.id if subject else None,
            deck_name=final_deck,
            front=item["front"],
            back=item["back"],
            hint=item.get("hint", ""),
            due_date=today,
            mastery_level="New",
        ))
        created += 1

    commit_changes()
    flash(f"Generated {created} AI flashcards for '{final_deck}' ({source_label})!", "success")
    return redirect(url_for("flashcards.index"))


@bp.post("/add")
@login_required
def add():
    front = (request.form.get("front") or "").strip()
    back = (request.form.get("back") or "").strip()
    hint = (request.form.get("hint") or "").strip()[:200]
    deck_name = (request.form.get("deck_name") or "Custom Deck").strip()[:120] or "Custom Deck"
    subject_id = request.form.get("subject_id", type=int)
    subject = Subject.query.filter_by(id=subject_id, user_id=current_user.id).first() if subject_id else None

    if len(front) < 2 or len(back) < 2:
        flash("Both Question (Front) and Answer (Back) are required.", "error")
        return redirect(url_for("flashcards.index"))

    db.session.add(Flashcard(
        user_id=current_user.id,
        subject_id=subject.id if subject else None,
        deck_name=deck_name,
        front=front,
        back=back,
        hint=hint,
        due_date=date.today(),
        mastery_level="New",
    ))
    commit_changes()
    flash("Flashcard added to your study deck.", "success")
    return redirect(url_for("flashcards.index"))


@bp.post("/<int:card_id>/review")
@login_required
def review(card_id):
    card = Flashcard.query.filter_by(id=card_id, user_id=current_user.id).first_or_404()
    payload = request.get_json(silent=True) or {}
    rating = (payload.get("rating") or request.form.get("rating") or "good").strip().lower()
    if rating not in ("again", "good", "easy"):
        rating = "good"

    today = date.today()
    card.review_count = (card.review_count or 0) + 1
    card.last_reviewed_at = datetime.now(timezone.utc)

    if rating == "again":
        card.interval_days = 0
        card.ease_factor = max(1.3, round((card.ease_factor or 2.5) - 0.2, 2))
        card.due_date = today
        card.mastery_level = "Learning"
    elif rating == "good":
        prev = card.interval_days or 0
        card.interval_days = 2 if prev < 2 else min(30, round(prev * 2))
        card.due_date = today + timedelta(days=card.interval_days)
        card.mastery_level = "Mastered" if card.interval_days >= 6 else "Learning"
    else:  # easy
        prev = card.interval_days or 0
        card.interval_days = 4 if prev < 2 else min(60, round(prev * 2.5))
        card.ease_factor = min(3.0, round((card.ease_factor or 2.5) + 0.15, 2))
        card.due_date = today + timedelta(days=card.interval_days)
        card.mastery_level = "Mastered"

    commit_changes()
    if request.is_json:
        return jsonify({
            "success": True,
            "id": card.id,
            "rating": rating,
            "interval_days": card.interval_days,
            "due_date": card.due_date.isoformat(),
            "mastery_level": card.mastery_level,
            "review_count": card.review_count,
        })
    flash(f"Card reviewed ({rating.title()}) · Next review on {card.due_date.strftime('%d %b')}.", "success")
    return redirect(url_for("flashcards.index"))


@bp.post("/<int:card_id>/delete")
@login_required
def delete(card_id):
    card = Flashcard.query.filter_by(id=card_id, user_id=current_user.id).first_or_404()
    db.session.delete(card)
    commit_changes()
    flash("Flashcard removed.", "success")
    return redirect(url_for("flashcards.index"))
