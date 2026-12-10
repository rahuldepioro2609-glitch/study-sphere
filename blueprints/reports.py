from datetime import date, timedelta
from io import BytesIO

from flask import Blueprint, abort, flash, make_response, redirect, render_template, url_for
from flask_login import current_user, login_required
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from models import FocusSession, Mark, StudyPlan, Subject, Topic

bp = Blueprint("reports", __name__, url_prefix="/reports")
REPORTS = {
    "academic": "Complete Academic Performance",
    "weak-topics": "Weak Topic Analysis",
    "monthly": "Monthly Study",
    "weekly": "Weekly Progress",
    "syllabus": "Syllabus Completion",
}


@bp.get("/")
@login_required
def index():
    user_id = current_user.id
    subjects = Subject.query.filter_by(user_id=user_id).order_by(Subject.name).all()
    marks = Mark.query.filter_by(user_id=user_id).order_by(Mark.exam_date, Mark.id).all()
    topics = Topic.query.filter_by(user_id=user_id).all()
    sessions = FocusSession.query.filter_by(user_id=user_id, completed=True).all()
    plans = StudyPlan.query.filter_by(user_id=user_id).all()

    subject_name = {s.id: s.name for s in subjects}
    overall_avg = round(sum(m.percentage for m in marks) / len(marks), 1) if marks else 0.0
    weak_marks = [m for m in marks if m.category == "Weak"]
    strong_marks = [m for m in marks if m.category == "Strong"]

    completed_topics = sum(1 for t in topics if t.status == "Completed")
    total_topics = len(topics)
    syllabus_pct = round((completed_topics / total_topics) * 100, 1) if total_topics else 0.0

    today = date.today()
    cutoff_30 = today - timedelta(days=30)
    cutoff_7 = today - timedelta(days=7)
    sessions_30d = [s for s in sessions if s.completed_at.date() >= cutoff_30]
    sessions_7d = [s for s in sessions if s.completed_at.date() >= cutoff_7]
    focus_hours_30d = round(sum(s.duration_minutes for s in sessions_30d) / 60, 1)
    focus_hours_7d = round(sum(s.duration_minutes for s in sessions_7d) / 60, 1)
    plans_30d = sum(1 for p in plans if cutoff_30 <= p.scheduled_date <= today)
    plans_7d = sum(1 for p in plans if cutoff_7 <= p.scheduled_date <= today)

    # Trend chart data (last 8 recorded marks)
    recent_marks = marks[-8:]
    trend_labels = [f"{m.topic_name[:14]} ({m.exam_date.strftime('%b %d')})" for m in recent_marks]
    trend_values = [round(m.percentage, 1) for m in recent_marks]

    # Data-driven insights
    by_subject = {}
    for m in marks:
        by_subject.setdefault(subject_name.get(m.subject_id, "Subject"), []).append(m.percentage)
    subject_avgs = {name: round(sum(vals) / len(vals), 1) for name, vals in by_subject.items()}

    insights = []
    if subject_avgs:
        top_subj = max(subject_avgs, key=subject_avgs.get)
        insights.append({
            "tone": "green",
            "title": f"Strongest in {top_subj}",
            "detail": f"Averaging {subject_avgs[top_subj]}% across {len(by_subject[top_subj])} recorded test(s).",
        })
    else:
        insights.append({
            "tone": "purple",
            "title": "No exam scores yet",
            "detail": "Add marks in My Performance to unlock subject-level trend insights.",
        })

    if weak_marks:
        weak_names = ", ".join(sorted({m.topic_name for m in weak_marks})[:3])
        insights.append({
            "tone": "red",
            "title": f"{len(weak_marks)} weak topic(s) flagged",
            "detail": f"Focus revision on {weak_names} before your next assessment.",
        })
    elif marks:
        insights.append({
            "tone": "green",
            "title": "Zero weak topics",
            "detail": "All recorded scores are currently above the 40% threshold.",
        })

    if focus_hours_7d > 0 or plans_7d > 0:
        insights.append({
            "tone": "purple",
            "title": f"{focus_hours_7d}h focused this week",
            "detail": f"{len(sessions_7d)} completed focus session(s) and {plans_7d} planned study block(s).",
        })
    else:
        insights.append({
            "tone": "orange",
            "title": "Start a focus session",
            "detail": "Completed Pomodoro or Deep Focus sessions will appear in your weekly & monthly PDFs.",
        })

    report_cards = [
        {
            "key": "academic",
            "title": REPORTS["academic"],
            "category": "EXECUTIVE SUMMARY",
            "accent": "indigo",
            "metric": f"{overall_avg}% avg · {len(marks)} scores" if marks else "Ready to export",
            "desc": "Comprehensive academic snapshot combining your marks, subject bar chart, and AI study guidance.",
            "includes": ["Student profile & KPI summary", "Subject-wise bar chart", "Full marks ledger & AI tips"],
        },
        {
            "key": "weak-topics",
            "title": REPORTS["weak-topics"],
            "category": "IMPROVEMENT PLAN",
            "accent": "rose",
            "metric": f"{len(weak_marks)} topic(s) flagged" if weak_marks else "0 weak topics",
            "desc": "Targeted breakdown of topics scoring 0–40% with priority revision recommendations.",
            "includes": ["Filtered weak-topic table", "Priority revision targets", "Next-step practice plan"],
        },
        {
            "key": "monthly",
            "title": REPORTS["monthly"],
            "category": "30-DAY ACTIVITY",
            "accent": "emerald",
            "metric": f"{focus_hours_30d}h focus · {plans_30d} plans",
            "desc": "Last 30 days of scheduled study sessions, completed focus hours, and recent exam trend.",
            "includes": ["30-day focus hours total", "Planned vs. completed log", "Recent marks chart"],
        },
        {
            "key": "weekly",
            "title": REPORTS["weekly"],
            "category": "7-DAY SPRINT",
            "accent": "amber",
            "metric": f"{focus_hours_7d}h focus · {plans_7d} plans",
            "desc": "Focused 7-day check-in covering this week's study blocks, focus time, and momentum.",
            "includes": ["7-day session breakdown", "Weekly focus duration", "Subject score overview"],
        },
        {
            "key": "syllabus",
            "title": REPORTS["syllabus"],
            "category": "CURRICULUM TRACKER",
            "accent": "violet",
            "metric": f"{syllabus_pct}% ({completed_topics}/{total_topics})",
            "desc": "Complete topic-by-topic syllabus audit with chapter organization, status, and deadlines.",
            "includes": ["Subject completion ratio", "Topic status & chapters", "Upcoming topic deadlines"],
        },
    ]

    return render_template(
        "reports.html",
        reports=REPORTS,
        report_cards=report_cards,
        summary={
            "overall_avg": overall_avg,
            "mark_count": len(marks),
            "weak_count": len(weak_marks),
            "strong_count": len(strong_marks),
            "focus_hours_30d": focus_hours_30d,
            "sessions_30d": len(sessions_30d),
            "syllabus_pct": syllabus_pct,
            "completed_topics": completed_topics,
            "total_topics": total_topics,
            "subject_count": len(subjects),
        },
        trend_labels=trend_labels,
        trend_values=trend_values,
        insights=insights,
    )


def build_summary_chart(labels, values):
    drawing = Drawing(460, 190)
    if not values:
        drawing.add(String(20, 90, "No performance data recorded yet.", fontSize=12))
        return drawing
    chart = VerticalBarChart()
    chart.x, chart.y, chart.width, chart.height = 42, 35, 390, 125
    chart.data = [values]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.boxAnchor = "ne"
    chart.categoryAxis.labels.angle = 25
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = 100
    chart.valueAxis.valueStep = 20
    chart.bars[0].fillColor = colors.HexColor("#6366f1")
    chart.valueAxis.strokeColor = colors.HexColor("#cbd5e1")
    chart.categoryAxis.strokeColor = colors.HexColor("#cbd5e1")
    drawing.add(chart)
    return drawing


@bp.get("/<string:report_type>.pdf")
@login_required
def download(report_type):
    from services.subscription_service import check_and_consume_feature

    if report_type not in REPORTS:
        abort(404)
    allowed, limit_msg, _ = check_and_consume_feature(
        current_user.id, "pdf_report", "PDF Study Reports"
    )
    if not allowed:
        flash(limit_msg, "error")
        return redirect(url_for("reports.index", upgrade="1"))
    user_id = current_user.id
    subjects = Subject.query.filter_by(user_id=user_id).order_by(Subject.name).all()
    marks = Mark.query.filter_by(user_id=user_id).order_by(Mark.exam_date).all()
    topics = Topic.query.filter_by(user_id=user_id).all()
    sessions = FocusSession.query.filter_by(user_id=user_id, completed=True).all()
    plans = StudyPlan.query.filter_by(user_id=user_id).all()
    subject_name = {s.id: s.name for s in subjects}
    filtered_marks = marks
    if report_type == "weak-topics":
        filtered_marks = [m for m in marks if m.category == "Weak"]
    elif report_type == "monthly":
        cutoff = date.today() - timedelta(days=30)
        filtered_marks = [m for m in marks if m.exam_date >= cutoff]

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=letter, rightMargin=0.65 * inch, leftMargin=0.65 * inch,
        topMargin=0.65 * inch, bottomMargin=0.65 * inch,
        title=REPORTS[report_type],
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("ReportTitle", parent=styles["Title"], alignment=TA_CENTER, textColor=colors.HexColor("#312e81"))
    story = [
        Paragraph("StudySphere", styles["Heading2"]),
        Paragraph(REPORTS[report_type], title_style),
        Paragraph(f"Prepared for {current_user.name} · {current_user.course} · {current_user.semester}", styles["Normal"]),
        Paragraph(f"Generated {date.today().strftime('%B %d, %Y')}", styles["Normal"]),
        Spacer(1, 16),
    ]
    all_avg = sum(m.percentage for m in marks) / len(marks) if marks else 0
    complete_count = sum(t.status == "Completed" for t in topics)
    focus_hours = sum(s.duration_minutes for s in sessions) / 60
    summary = [
        ["Subjects", "Overall marks average", "Syllabus complete", "Focus hours"],
        [str(len(subjects)), f"{all_avg:.1f}%", f"{complete_count}/{len(topics)}", f"{focus_hours:.1f}"],
    ]
    summary_table = Table(summary, colWidths=[1.55 * inch] * 4)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#3730a3")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dbe3f0")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
    ]))
    story.extend([summary_table, Spacer(1, 16), Paragraph("Performance overview", styles["Heading2"])])
    by_subject = {}
    for mark in filtered_marks:
        by_subject.setdefault(subject_name.get(mark.subject_id, "Subject"), []).append(mark.percentage)
    labels = list(by_subject)
    values = [round(sum(scores) / len(scores), 1) for scores in by_subject.values()]
    story.extend([build_summary_chart(labels, values), Spacer(1, 10)])

    if report_type == "syllabus":
        story.append(Paragraph("Syllabus progress", styles["Heading2"]))
        rows = [["Subject", "Topic", "Chapter", "Status", "Deadline"]]
        for topic in topics:
            rows.append([
                subject_name.get(topic.subject_id, "Subject"), topic.title, topic.chapter_name,
                topic.status, topic.deadline.isoformat() if topic.deadline else "—",
            ])
    elif report_type in {"monthly", "weekly"}:
        cutoff = date.today() - timedelta(days=30 if report_type == "monthly" else 7)
        window_sessions = [s for s in sessions if s.completed_at.date() >= cutoff]
        rows = [["Date", "Study session", "Status", "Hours"]]
        for plan in plans:
            if cutoff <= plan.scheduled_date <= date.today():
                rows.append([
                    plan.scheduled_date.isoformat(), plan.title, plan.status,
                    f"{plan.duration_hours:.1f}",
                ])
        story.append(Paragraph(
            f"Completed focus time in period: {sum(s.duration_minutes for s in window_sessions)/60:.1f} hours",
            styles["Normal"],
        ))
    else:
        rows = [["Date", "Subject", "Topic", "Score", "Category"]]
        for mark in filtered_marks:
            rows.append([
                mark.exam_date.isoformat(), subject_name.get(mark.subject_id, "Subject"),
                mark.topic_name, f"{mark.obtained_marks:g}/{mark.max_marks:g} ({mark.percentage:.1f}%)",
                mark.category,
            ])
        weak = [m for m in marks if m.category == "Weak"]
        if weak:
            story.extend([
                Paragraph("Personalized recommendations", styles["Heading2"]),
                Paragraph("Prioritize " + ", ".join(sorted({m.topic_name for m in weak[:8]})) +
                          "; schedule spaced revision and a practice test after review.", styles["Normal"]),
                Spacer(1, 10),
            ])
    story.append(Paragraph("Detailed records", styles["Heading2"]))
    detail = Table(rows, repeatRows=1, colWidths=None)
    detail.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#dbe3f0")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(detail)
    document.build(story)
    response = make_response(buffer.getvalue())
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'attachment; filename="studysphere-{report_type}.pdf"'
    return response
