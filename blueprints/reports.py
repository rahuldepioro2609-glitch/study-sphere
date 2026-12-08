from datetime import date, timedelta
from io import BytesIO

from flask import Blueprint, abort, make_response
from flask_login import current_user, login_required
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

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
    from flask import render_template
    return render_template("reports.html", reports=REPORTS)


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
    if report_type not in REPORTS:
        abort(404)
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
