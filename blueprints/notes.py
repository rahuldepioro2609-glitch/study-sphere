from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import commit_changes, parse_date, require_csrf
from extensions import db
from models import StickyNote, Task

bp = Blueprint("notes", __name__, url_prefix="/notes")
PRIORITIES = {"High", "Medium", "Low"}
NOTE_COLORS = {"#fef3c7", "#fce7f3", "#dbeafe", "#dcfce7", "#ede9fe", "#ffedd5"}


@bp.get("/")
@login_required
def index():
    notes = StickyNote.query.filter_by(user_id=current_user.id).order_by(StickyNote.updated_at.desc()).all()
    tasks = Task.query.filter_by(user_id=current_user.id).order_by(
        Task.is_completed.asc(), Task.due_date.asc()
    ).all()
    return render_template("notes.html", notes=notes, tasks=tasks, colors=sorted(NOTE_COLORS))


@bp.post("/notes/add")
@login_required
def add_note():
    require_csrf()
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    color = request.form.get("color", "#fef3c7")
    if not title or len(title) > 120 or not content:
        flash("Note title and content are required.", "error")
    elif color not in NOTE_COLORS:
        flash("Choose one of the available note colors.", "error")
    else:
        db.session.add(StickyNote(user_id=current_user.id, title=title, content=content, color=color))
        commit_changes()
        flash("Note created.", "success")
    return redirect(url_for("notes.index"))


@bp.post("/notes/<int:note_id>/edit")
@login_required
def edit_note(note_id):
    require_csrf()
    note = StickyNote.query.filter_by(id=note_id, user_id=current_user.id).first_or_404()
    title, content = request.form.get("title", "").strip(), request.form.get("content", "").strip()
    color = request.form.get("color", "#fef3c7")
    if not title or len(title) > 120 or not content or color not in NOTE_COLORS:
        flash("Enter a note title and content and choose a valid color.", "error")
    else:
        note.title, note.content, note.color = title[:120], content, color
        commit_changes()
        flash("Note updated.", "success")
    return redirect(url_for("notes.index"))


@bp.post("/notes/<int:note_id>/delete")
@login_required
def delete_note(note_id):
    require_csrf()
    db.session.delete(StickyNote.query.filter_by(id=note_id, user_id=current_user.id).first_or_404())
    commit_changes()
    flash("Note deleted.", "success")
    return redirect(url_for("notes.index"))


@bp.post("/tasks/add")
@login_required
def add_task():
    require_csrf()
    title = request.form.get("title", "").strip()
    priority = request.form.get("priority", "Medium")
    if not title or len(title) > 180 or priority not in PRIORITIES:
        flash("Enter a task and choose a valid priority.", "error")
        return redirect(url_for("notes.index"))
    try:
        due_date = parse_date(request.form.get("due_date"), "Due date", optional=True)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("notes.index"))
    db.session.add(Task(user_id=current_user.id, title=title, priority=priority, due_date=due_date))
    commit_changes()
    flash("Task created.", "success")
    return redirect(url_for("notes.index"))


@bp.post("/tasks/<int:task_id>/edit")
@login_required
def edit_task(task_id):
    require_csrf()
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    title = request.form.get("title", "").strip()
    priority = request.form.get("priority", "Medium")
    if not title or len(title) > 180 or priority not in PRIORITIES:
        flash("Enter a task and choose a valid priority.", "error")
    else:
        try:
            task.title, task.priority = title, priority
            task.due_date = parse_date(request.form.get("due_date"), "Due date", optional=True)
            commit_changes()
            flash("Task updated.", "success")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")
    return redirect(url_for("notes.index"))


@bp.post("/tasks/<int:task_id>/toggle")
@login_required
def toggle_task(task_id):
    require_csrf()
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    task.is_completed = not task.is_completed
    commit_changes()
    return redirect(url_for("notes.index"))


@bp.post("/tasks/<int:task_id>/delete")
@login_required
def delete_task(task_id):
    require_csrf()
    db.session.delete(Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404())
    commit_changes()
    flash("Task deleted.", "success")
    return redirect(url_for("notes.index"))
