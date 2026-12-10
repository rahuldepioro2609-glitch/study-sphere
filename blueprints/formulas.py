from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from common import commit_changes
from extensions import db
from models import FormulaCard, Subject

bp = Blueprint("formulas", __name__, url_prefix="/formulas")

FORMULA_CATEGORIES = ["DSA", "DBMS", "OS", "CN", "Maths", "Physics", "General"]

CURATED_FORMULAS = [
    {
        "category": "DSA",
        "title": "Master Theorem (Divide & Conquer)",
        "formula_text": "T(n) = aT(n/b) + f(n)  |  Compare f(n) with n^(log_b a)",
        "explanation": "Case 1: f(n) smaller → Θ(n^(log_b a)). Case 2: equal → Θ(n^(log_b a) log n). Case 3: f(n) larger → Θ(f(n)).",
    },
    {
        "category": "DSA",
        "title": "Common Time Complexities (Fast → Slow)",
        "formula_text": "O(1) < O(log n) < O(n) < O(n log n) < O(n²) < O(2ⁿ) < O(n!)",
        "explanation": "Binary Search: O(log n), Merge/Quick Sort avg: O(n log n), Dijkstra (heap): O((V+E) log V).",
    },
    {
        "category": "DBMS",
        "title": "ACID Transaction Properties",
        "formula_text": "Atomicity · Consistency · Isolation · Durability",
        "explanation": "Ensures reliable database transactions even during concurrent access or system crashes.",
    },
    {
        "category": "DBMS",
        "title": "Normalization Quick Rule (1NF → BCNF)",
        "formula_text": "1NF: Atomic | 2NF: No Partial Dep | 3NF: No Transitive Dep | BCNF: LHS = Superkey",
        "explanation": "Memory trick: 'The key, the whole key (2NF), and nothing but the key (3NF)'.",
    },
    {
        "category": "OS",
        "title": "Effective Memory Access Time (EMAT)",
        "formula_text": "EMAT = h(TLB + Mem) + (1 - h)(TLB + 2·Mem)",
        "explanation": "Where h is TLB hit ratio, TLB is TLB lookup time, and Mem is main memory access time.",
    },
    {
        "category": "OS",
        "title": "CPU Scheduling Metrics",
        "formula_text": "TAT = CT - AT   |   WT = TAT - BT   |   RT = FirstRun - AT",
        "explanation": "Turnaround Time (TAT), Waiting Time (WT), Response Time (RT) from Arrival (AT), Burst (BT), Completion (CT).",
    },
    {
        "category": "CN",
        "title": "Shannon–Hartley Channel Capacity",
        "formula_text": "C = B · log₂(1 + S/N)   (bits/sec)",
        "explanation": "Maximum error-free data rate C for bandwidth B (Hz) and linear Signal-to-Noise Ratio S/N.",
    },
    {
        "category": "CN",
        "title": "Stop-and-Wait Efficiency",
        "formula_text": "η = 1 / (1 + 2a),   where a = Tp / Tt",
        "explanation": "Tp = Propagation delay (d/v), Tt = Transmission delay (L/B). Sliding window multiplies numerator by W.",
    },
    {
        "category": "Maths",
        "title": "Bayes' Theorem",
        "formula_text": "P(A|B) = [ P(B|A) · P(A) ] / P(B)",
        "explanation": "Updates prior probability P(A) given new evidence B. Essential for Probability & ML exams.",
    },
    {
        "category": "Maths",
        "title": "Euler's Formula & Identity",
        "formula_text": "e^(iθ) = cos(θ) + i·sin(θ)   ⇒   e^(iπ) + 1 = 0",
        "explanation": "Links exponential functions, trigonometry, and complex numbers in Engineering Maths & Signals.",
    },
    {
        "category": "Physics",
        "title": "Equations of Uniformly Accelerated Motion",
        "formula_text": "v = u + at  |  s = ut + ½at²  |  v² = u² + 2as",
        "explanation": "Standard kinematic equations for constant acceleration a, initial velocity u, final velocity v.",
    },
    {
        "category": "Physics",
        "title": "de Broglie Wavelength",
        "formula_text": "λ = h / p = h / (mv)",
        "explanation": "Relates wave nature (wavelength λ) to particle momentum p using Planck's constant h = 6.626×10⁻³⁴ J·s.",
    },
]


@bp.get("/")
@login_required
def index():
    category = (request.args.get("category") or "All").strip()
    query = (request.args.get("q") or "").strip().lower()

    subjects = Subject.query.filter_by(user_id=current_user.id).order_by(Subject.name).all()
    q_obj = FormulaCard.query.filter_by(user_id=current_user.id)
    if category == "Pinned":
        q_obj = q_obj.filter_by(is_pinned=True)
    elif category in FORMULA_CATEGORIES:
        q_obj = q_obj.filter_by(category=category)

    my_cards = q_obj.order_by(FormulaCard.is_pinned.desc(), FormulaCard.created_at.desc()).all()
    if query:
        my_cards = [
            c for c in my_cards
            if query in c.title.lower() or query in c.formula_text.lower() or query in c.explanation.lower() or query in c.category.lower()
        ]

    curated = list(CURATED_FORMULAS)
    if category in FORMULA_CATEGORIES:
        curated = [c for c in curated if c["category"] == category]
    elif category == "Pinned":
        curated = []
    if query:
        curated = [
            c for c in curated
            if query in c["title"].lower() or query in c["formula_text"].lower() or query in c["explanation"].lower() or query in c["category"].lower()
        ]

    return render_template(
        "formulas.html",
        categories=FORMULA_CATEGORIES,
        active_category=category,
        search_query=request.args.get("q", ""),
        my_cards=my_cards,
        curated=curated,
        subjects=subjects,
    )


@bp.post("/add")
@login_required
def add():
    title = (request.form.get("title") or "").strip()[:140]
    formula_text = (request.form.get("formula_text") or "").strip()[:800]
    explanation = (request.form.get("explanation") or "").strip()[:800]
    category = (request.form.get("category") or "General").strip()
    if category not in FORMULA_CATEGORIES:
        category = "General"
    subject_id = request.form.get("subject_id", type=int)
    subject = Subject.query.filter_by(id=subject_id, user_id=current_user.id).first() if subject_id else None
    is_pinned = request.form.get("is_pinned") == "1"

    if len(title) < 2 or len(formula_text) < 2:
        flash("Both Formula Title and Formula/Rule are required.", "error")
        return redirect(url_for("formulas.index"))

    db.session.add(FormulaCard(
        user_id=current_user.id,
        subject_id=subject.id if subject else None,
        category=category,
        title=title,
        formula_text=formula_text,
        explanation=explanation,
        is_pinned=is_pinned,
    ))
    commit_changes()
    flash(f"Saved '{title}' to your Formula Vault!", "success")
    return redirect(url_for("formulas.index"))


@bp.post("/<int:card_id>/pin")
@login_required
def toggle_pin(card_id):
    card = FormulaCard.query.filter_by(id=card_id, user_id=current_user.id).first_or_404()
    card.is_pinned = not card.is_pinned
    commit_changes()
    flash(f"{'Pinned' if card.is_pinned else 'Unpinned'} '{card.title}'.", "success")
    return redirect(url_for("formulas.index"))


@bp.post("/<int:card_id>/delete")
@login_required
def delete(card_id):
    card = FormulaCard.query.filter_by(id=card_id, user_id=current_user.id).first_or_404()
    db.session.delete(card)
    commit_changes()
    flash("Formula card removed.", "success")
    return redirect(url_for("formulas.index"))
