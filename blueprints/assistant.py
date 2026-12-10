from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import commit_changes
from extensions import db
from models import AssistantMessage, Mark, StickyNote, Subject, Topic, TopicMastery
from services.ai_engine import AI_ASSISTANTS, ask_depali_assistant, get_assistant_profile

bp = Blueprint("assistant", __name__, url_prefix="/assistant")


def _build_student_context(user):
    subjects = Subject.query.filter_by(user_id=user.id).order_by(Subject.name.asc()).all()
    masteries = (
        TopicMastery.query.filter_by(user_id=user.id)
        .order_by(TopicMastery.accuracy.asc())
        .all()
    )
    weak_topics = [f"{m.topic_name} ({m.subject_name}, {m.accuracy:.0f}%)" for m in masteries if m.status == "Weak"]
    if not weak_topics:
        weak_marks = (
            Mark.query.filter_by(user_id=user.id, category="Weak")
            .order_by(Mark.percentage.asc())
            .limit(6)
            .all()
        )
        weak_topics = [f"{m.topic_name} ({m.percentage:.0f}%)" for m in weak_marks]

    pending_topics = [
        f"{t.title} ({t.subject.name})"
        for t in Topic.query.filter_by(user_id=user.id)
        .filter(Topic.status != "Completed")
        .order_by(Topic.deadline.asc().nullslast())
        .limit(10)
        .all()
    ]
    marks = Mark.query.filter_by(user_id=user.id).all()
    avg_score = round(sum(m.percentage for m in marks) / len(marks), 1) if marks else 0.0
    return {
        "name": user.name,
        "course": user.course,
        "semester": user.semester,
        "study_goal": user.daily_study_goal_hours,
        "subjects": [s.name for s in subjects],
        "weak_topics": weak_topics,
        "pending_topics": pending_topics,
        "avg_score": avg_score,
    }


@bp.get("/")
@login_required
def index():
    messages = (
        AssistantMessage.query.filter_by(user_id=current_user.id)
        .order_by(AssistantMessage.created_at.asc(), AssistantMessage.id.asc())
        .limit(60)
        .all()
    )
    context = _build_student_context(current_user)
    mentor = get_assistant_profile(getattr(current_user, "preferred_assistant", "depali"))
    return render_template(
        "assistant.html",
        messages=messages,
        context=context,
        mentor=mentor,
        assistants=AI_ASSISTANTS,
    )


@bp.post("/select")
@login_required
def select_assistant():
    payload = request.get_json(silent=True) or {}
    key = (payload.get("assistant_key") or request.form.get("assistant_key") or "").strip().lower()
    valid_keys = {a["key"] for a in AI_ASSISTANTS}
    if key not in valid_keys:
        if request.is_json:
            return jsonify({"error": "Invalid AI assistant selection."}), 400
        flash("Invalid AI assistant selection.", "error")
        return redirect(url_for("assistant.index"))

    current_user.preferred_assistant = key
    commit_changes()
    mentor = get_assistant_profile(key)
    if request.is_json:
        return jsonify({"success": True, "assistant": mentor})
    flash(f"{mentor['name']} is now your active AI Assistant!", "success")
    return redirect(url_for("assistant.index"))


@bp.get("/history")
@login_required
def history():
    mentor = get_assistant_profile(getattr(current_user, "preferred_assistant", "depali"))
    rows = (
        AssistantMessage.query.filter_by(user_id=current_user.id)
        .order_by(AssistantMessage.id.desc())
        .limit(12)
        .all()
    )
    rows.reverse()
    return jsonify({
        "assistant": mentor,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "source": m.source,
                "created_at": m.created_at.strftime("%H:%M"),
            }
            for m in rows
        ],
    })


@bp.post("/chat")
@login_required
def chat():
    from services.subscription_service import check_and_consume_feature

    payload = request.get_json(silent=True) or {}
    message_text = (payload.get("message") or request.form.get("message") or "").strip()
    mentor_key = (payload.get("assistant_key") or getattr(current_user, "preferred_assistant", "depali")).strip().lower()
    mentor = get_assistant_profile(mentor_key)
    if not message_text:
        return jsonify({"error": f"Please enter a message for {mentor['name']}."}), 400
    if len(message_text) > 2000:
        return jsonify({"error": "Message is too long (max 2000 characters)."}), 400

    allowed, limit_msg, usage = check_and_consume_feature(
        current_user.id, "ai_chat", "AI Assistant Chat"
    )
    if not allowed:
        return jsonify({
            "error": limit_msg,
            "upgrade_required": True,
            "usage": usage,
        }), 402

    recent = (
        AssistantMessage.query.filter_by(user_id=current_user.id)
        .order_by(AssistantMessage.id.desc())
        .limit(8)
        .all()
    )
    recent.reverse()
    history_payload = [{"role": m.role, "content": m.content} for m in recent]

    user_msg = AssistantMessage(
        user_id=current_user.id,
        role="user",
        content=message_text,
        source="Student",
    )
    db.session.add(user_msg)

    student_context = _build_student_context(current_user)
    reply_text, source = ask_depali_assistant(
        message_text,
        student_context,
        history=history_payload,
        assistant_key=mentor["key"],
    )

    assistant_msg = AssistantMessage(
        user_id=current_user.id,
        role="assistant",
        content=reply_text,
        source=source,
    )
    db.session.add(assistant_msg)
    commit_changes()

    return jsonify({
        "reply": reply_text,
        "source": source,
        "assistant": mentor,
        "message_id": assistant_msg.id,
        "created_at": assistant_msg.created_at.strftime("%H:%M"),
        "usage": usage,
    })


@bp.post("/save-note")
@login_required
def save_note():
    mentor = get_assistant_profile(getattr(current_user, "preferred_assistant", "depali"))
    payload = request.get_json(silent=True) or {}
    content = (payload.get("content") or request.form.get("content") or "").strip()
    title = (payload.get("title") or request.form.get("title") or f"{mentor['name']} AI Note").strip()[:120]
    if not content:
        return jsonify({"error": "Nothing to save."}), 400

    note = StickyNote(
        user_id=current_user.id,
        title=title or f"{mentor['name']} AI Note",
        content=content[:3000],
        color="#e0e7ff",
    )
    db.session.add(note)
    commit_changes()
    return jsonify({"success": True, "note_id": note.id})


@bp.post("/clear")
@login_required
def clear():
    AssistantMessage.query.filter_by(user_id=current_user.id).delete()
    commit_changes()
    if request.is_json:
        return jsonify({"success": True})
    return redirect(url_for("assistant.index"))


@bp.get("/search")
@login_required
def command_search():
    q = (request.args.get("q") or "").strip().lower()
    mentor = get_assistant_profile(getattr(current_user, "preferred_assistant", "depali"))
    pages = [
        {"type": "Page", "title": "Dashboard", "subtitle": "Overview & KPIs", "url": url_for("dashboard.index")},
        {"type": "Page", "title": f"Your AI Assistant ({mentor['name']})", "subtitle": "Switch between Rushda, Priyanka, Deepika & Deepali", "url": url_for("assistant.index")},
        {"type": "Page", "title": "AI Tests & Quizzes", "subtitle": "Generate topic-wise Gemini quizzes", "url": url_for("ai_test.index")},
        {"type": "Page", "title": "Smart Syllabus Tracker", "subtitle": "Import syllabus & track completion", "url": url_for("syllabus.index")},
        {"type": "Page", "title": "AI Study Planner", "subtitle": "Daily, Weekly & Monthly schedule", "url": url_for("planner.index")},
        {"type": "Page", "title": "Focus Mode", "subtitle": "Forest Pomodoro timer", "url": url_for("focus.index")},
        {"type": "Page", "title": "My Performance", "subtitle": "Marks & weak-topic engine", "url": url_for("marks.index")},
        {"type": "Page", "title": "Notes & To-Do", "subtitle": "Sticky notes & task checklist", "url": url_for("notes.index")},
        {"type": "Page", "title": "Analytics", "subtitle": "Interactive charts & AI insights", "url": url_for("analytics.index")},
        {"type": "Page", "title": "PDF Reports", "subtitle": "Download academic performance PDFs", "url": url_for("reports.index")},
        {"type": "Page", "title": "Profile & Goals", "subtitle": "Photo, goals & login email alerts", "url": url_for("auth.profile")},
    ]

    results = []
    for p in pages:
        if not q or q in p["title"].lower() or q in p["subtitle"].lower():
            results.append(p)

    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name.asc()).all()
    for s in subjects:
        if not q or q in s.name.lower() or q in s.code.lower():
            results.append({
                "type": "Subject",
                "title": s.name,
                "subtitle": f"{s.code or 'Subject'} · View syllabus",
                "url": url_for("syllabus.index", subject_id=s.id),
            })

    topics = (
        Topic.query.filter_by(user_id=current_user.id)
        .order_by(Topic.id.desc())
        .limit(40)
        .all()
    )
    for t in topics:
        if not q or q in t.title.lower() or q in t.chapter_name.lower() or q in t.subject.name.lower():
            results.append({
                "type": "AI Quiz",
                "title": t.title,
                "subtitle": f"{t.subject.name} · {t.status} · Launch AI Quiz",
                "url": url_for("ai_test.topic_quiz", topic_id=t.id),
            })

    return jsonify({"results": results[:14]})
