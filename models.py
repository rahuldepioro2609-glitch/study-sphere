from datetime import date, datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    course = db.Column(db.String(120), default="B.Tech Computer Science", nullable=False)
    branch = db.Column(db.String(120), default="", nullable=False)
    college = db.Column(db.String(160), default="", nullable=False)
    semester = db.Column(db.String(40), default="Semester 1", nullable=False)
    daily_study_goal_hours = db.Column(db.Float, default=3.0, nullable=False)
    daily_focus_goal_mins = db.Column(db.Integer, default=60, nullable=False)
    streak_count = db.Column(db.Integer, default=0, nullable=False)
    last_active_date = db.Column(db.Date, nullable=True)
    avatar_data = db.Column(db.Text, nullable=True)
    email_login_alerts = db.Column(db.Boolean, default=True, nullable=False)
    notifications_enabled = db.Column(db.Boolean, default=True, nullable=False)
    privacy_hide_email = db.Column(db.Boolean, default=False, nullable=False)
    preferred_assistant = db.Column(db.String(30), default="depali", nullable=False)
    exam_name = db.Column(db.String(120), default="", nullable=False)
    next_exam_date = db.Column(db.Date, nullable=True)
    referral_code = db.Column(db.String(20), unique=True, nullable=True, index=True)
    referred_by_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    referral_bonus_days = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    subjects = db.relationship("Subject", back_populates="user", cascade="all, delete-orphan")
    topics = db.relationship("Topic", back_populates="user", cascade="all, delete-orphan")
    marks = db.relationship("Mark", back_populates="user", cascade="all, delete-orphan")
    study_plans = db.relationship("StudyPlan", back_populates="user", cascade="all, delete-orphan")
    tasks = db.relationship("Task", back_populates="user", cascade="all, delete-orphan")
    sticky_notes = db.relationship("StickyNote", back_populates="user", cascade="all, delete-orphan")
    focus_sessions = db.relationship("FocusSession", back_populates="user", cascade="all, delete-orphan")
    test_attempts = db.relationship("TestAttempt", back_populates="user", cascade="all, delete-orphan")
    syllabus_documents = db.relationship("SyllabusDocument", back_populates="user", cascade="all, delete-orphan")
    topic_masteries = db.relationship("TopicMastery", back_populates="user", cascade="all, delete-orphan")
    assistant_messages = db.relationship("AssistantMessage", back_populates="user", cascade="all, delete-orphan")
    subscriptions = db.relationship("UserSubscription", back_populates="user", cascade="all, delete-orphan")
    transactions = db.relationship("PaymentTransaction", back_populates="user", cascade="all, delete-orphan")
    support_tickets = db.relationship("SupportTicket", back_populates="user", cascade="all, delete-orphan")
    feature_usages = db.relationship("FeatureUsage", back_populates="user", cascade="all, delete-orphan")
    exam_packs = db.relationship("ExamPack", back_populates="user", cascade="all, delete-orphan")
    flashcards = db.relationship("Flashcard", back_populates="user", cascade="all, delete-orphan")
    attendance_records = db.relationship("AttendanceRecord", back_populates="user", cascade="all, delete-orphan")
    formula_cards = db.relationship("FormulaCard", back_populates="user", cascade="all, delete-orphan")
    doubt_snaps = db.relationship("DoubtSnap", back_populates="user", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    code = db.Column(db.String(30), nullable=False, default="")
    color = db.Column(db.String(7), nullable=False, default="#6366f1")
    target_percentage = db.Column(db.Float, nullable=False, default=75)
    user = db.relationship("User", back_populates="subjects")
    topics = db.relationship("Topic", back_populates="subject", cascade="all, delete-orphan")
    marks = db.relationship("Mark", back_populates="subject", cascade="all, delete-orphan")
    study_plans = db.relationship("StudyPlan", back_populates="subject")
    focus_sessions = db.relationship("FocusSession", back_populates="subject")
    syllabus_documents = db.relationship("SyllabusDocument", back_populates="subject", cascade="all, delete-orphan")


class Topic(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="CASCADE"), nullable=False)
    unit_name = db.Column(db.String(120), nullable=False, default="Unit 1")
    chapter_name = db.Column(db.String(120), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Pending")
    deadline = db.Column(db.Date, nullable=True)
    revision_count = db.Column(db.Integer, nullable=False, default=0)
    last_revised_at = db.Column(db.DateTime(timezone=True), nullable=True)
    user = db.relationship("User", back_populates="topics")
    subject = db.relationship("Subject", back_populates="topics")
    study_plans = db.relationship("StudyPlan", back_populates="topic")


class SyllabusDocument(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="CASCADE"), nullable=False)
    raw_text = db.Column(db.Text, nullable=False)
    parsed_units_json = db.Column(db.Text, nullable=False, default="[]")
    source = db.Column(db.String(40), nullable=False, default="Auto Parser")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    user = db.relationship("User", back_populates="syllabus_documents")
    subject = db.relationship("Subject", back_populates="syllabus_documents")


class Mark(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="CASCADE"), nullable=False)
    topic_name = db.Column(db.String(160), nullable=False)
    max_marks = db.Column(db.Float, nullable=False)
    obtained_marks = db.Column(db.Float, nullable=False)
    percentage = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(20), nullable=False)
    exam_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    user = db.relationship("User", back_populates="marks")
    subject = db.relationship("Subject", back_populates="marks")


class StudyPlan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("topic.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(180), nullable=False)
    plan_type = db.Column(db.String(20), nullable=False, default="Daily")
    scheduled_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=True)
    duration_hours = db.Column(db.Float, nullable=False, default=1)
    priority = db.Column(db.String(10), nullable=False, default="Medium")
    status = db.Column(db.String(20), nullable=False, default="Pending")
    user = db.relationship("User", back_populates="study_plans")
    subject = db.relationship("Subject", back_populates="study_plans")
    topic = db.relationship("Topic", back_populates="study_plans")


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    priority = db.Column(db.String(10), nullable=False, default="Medium")
    due_date = db.Column(db.Date, nullable=True)
    is_completed = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    user = db.relationship("User", back_populates="tasks")


class StickyNote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    content = db.Column(db.Text, nullable=False)
    color = db.Column(db.String(7), nullable=False, default="#fef3c7")
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    user = db.relationship("User", back_populates="sticky_notes")


class FocusSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    mode = db.Column(db.String(20), nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False)
    tree_stage = db.Column(db.Integer, nullable=False, default=4)
    completed = db.Column(db.Boolean, nullable=False, default=True)
    completed_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    user = db.relationship("User", back_populates="focus_sessions")
    subject = db.relationship("Subject", back_populates="focus_sessions")


class TestAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("topic.id", ondelete="SET NULL"), nullable=True)
    subject_name = db.Column(db.String(120), nullable=False)
    topic_name = db.Column(db.String(160), nullable=False, default="")
    difficulty = db.Column(db.String(20), nullable=False, default="Medium")
    question_type = db.Column(db.String(30), nullable=False, default="Mixed")
    time_limit_minutes = db.Column(db.Integer, nullable=False, default=10)
    time_spent_seconds = db.Column(db.Integer, nullable=False, default=0)
    source = db.Column(db.String(40), nullable=False, default="Demo Question Bank")
    total_questions = db.Column(db.Integer, nullable=False, default=10)
    correct_count = db.Column(db.Integer, nullable=False, default=0)
    percentage = db.Column(db.Float, nullable=False, default=0.0)
    category = db.Column(db.String(20), nullable=False, default="Weak")
    questions_json = db.Column(db.Text, nullable=False)
    answers_json = db.Column(db.Text, nullable=False)
    topic_breakdown_json = db.Column(db.Text, nullable=False)
    weak_topics_json = db.Column(db.Text, nullable=False)
    ai_feedback = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="test_attempts")
    subject = db.relationship("Subject")
    topic = db.relationship("Topic")


class TopicMastery(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("topic.id", ondelete="SET NULL"), nullable=True)
    subject_name = db.Column(db.String(120), nullable=False)
    topic_name = db.Column(db.String(160), nullable=False)
    attempts_count = db.Column(db.Integer, nullable=False, default=0)
    total_questions = db.Column(db.Integer, nullable=False, default=0)
    total_correct = db.Column(db.Integer, nullable=False, default=0)
    last_score = db.Column(db.Float, nullable=False, default=0.0)
    previous_score = db.Column(db.Float, nullable=True)
    best_score = db.Column(db.Float, nullable=False, default=0.0)
    accuracy = db.Column(db.Float, nullable=False, default=0.0)
    status = db.Column(db.String(20), nullable=False, default="Weak")
    recommended_difficulty = db.Column(db.String(20), nullable=False, default="Easy")
    last_attempted_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="topic_masteries")
    subject = db.relationship("Subject")
    topic = db.relationship("Topic")


class AssistantMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False, default="user")
    content = db.Column(db.Text, nullable=False)
    source = db.Column(db.String(40), nullable=False, default="Deepali AI")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="assistant_messages")


class SubscriptionPlan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    price = db.Column(db.Integer, nullable=False, default=0)
    billing_interval = db.Column(db.String(20), nullable=False, default="forever")
    duration_days = db.Column(db.Integer, nullable=False, default=0)
    features_json = db.Column(db.Text, nullable=False, default="[]")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    subscriptions = db.relationship("UserSubscription", back_populates="plan")


class UserSubscription(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_id = db.Column(db.Integer, db.ForeignKey("subscription_plan.id"), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="FREE", index=True)
    starts_at = db.Column(db.DateTime(timezone=True), nullable=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)
    payment_id = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User", back_populates="subscriptions")
    plan = db.relationship("SubscriptionPlan", back_populates="subscriptions")
    transactions = db.relationship("PaymentTransaction", back_populates="subscription")


class PaymentTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subscription_id = db.Column(db.Integer, db.ForeignKey("user_subscription.id", ondelete="SET NULL"), nullable=True)
    gateway = db.Column(db.String(30), nullable=False, default="upi")
    gateway_order_id = db.Column(db.String(120), unique=True, nullable=False, index=True)
    gateway_payment_id = db.Column(db.String(120), unique=True, nullable=True, index=True)
    amount = db.Column(db.Integer, nullable=False, default=0)
    coupon_code = db.Column(db.String(32), nullable=False, default="")
    discount_amount = db.Column(db.Integer, nullable=False, default=0)
    currency = db.Column(db.String(10), nullable=False, default="INR")
    status = db.Column(db.String(24), nullable=False, default="PENDING", index=True)
    failure_reason = db.Column(db.String(255), nullable=False, default="")
    verified_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="transactions")
    subscription = db.relationship("UserSubscription", back_populates="transactions")


class SupportTicket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    category = db.Column(db.String(40), nullable=False, default="General")
    subject = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Open")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="support_tickets")


class FeatureUsage(db.Model):
    __table_args__ = (
        db.UniqueConstraint("user_id", "feature_key", name="uq_feature_usage_user_feature"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    feature_key = db.Column(db.String(40), nullable=False, index=True)
    usage_count = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User", back_populates="feature_usages")


class ExamPack(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(160), nullable=False)
    doc_type = db.Column(db.String(30), nullable=False, default="Notes")
    source_filename = db.Column(db.String(160), nullable=False, default="")
    cheat_sheet_json = db.Column(db.Text, nullable=False, default="[]")
    expected_questions_json = db.Column(db.Text, nullable=False, default="[]")
    mcqs_json = db.Column(db.Text, nullable=False, default="[]")
    study_tip = db.Column(db.Text, nullable=False, default="")
    ai_source = db.Column(db.String(40), nullable=False, default="Smart Analyzer")
    mentor_name = db.Column(db.String(40), nullable=False, default="Deepali")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="exam_packs")
    subject = db.relationship("Subject")


class CouponCode(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    discount_type = db.Column(db.String(16), nullable=False, default="percent")  # percent | flat
    discount_value = db.Column(db.Integer, nullable=False, default=10)
    applicable_plan = db.Column(db.String(20), nullable=False, default="all")  # all | monthly | yearly
    max_uses = db.Column(db.Integer, nullable=False, default=0)  # 0 = unlimited
    used_count = db.Column(db.Integer, nullable=False, default=0)
    expires_at = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class ReferralLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    referrer_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    referred_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    reward_days = db.Column(db.Integer, nullable=False, default=7)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    referrer = db.relationship("User", foreign_keys=[referrer_id])
    referred_user = db.relationship("User", foreign_keys=[referred_user_id])


class Flashcard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    deck_name = db.Column(db.String(120), nullable=False, default="General")
    front = db.Column(db.Text, nullable=False)
    back = db.Column(db.Text, nullable=False)
    hint = db.Column(db.String(200), nullable=False, default="")
    interval_days = db.Column(db.Integer, nullable=False, default=0)
    ease_factor = db.Column(db.Float, nullable=False, default=2.5)
    review_count = db.Column(db.Integer, nullable=False, default=0)
    mastery_level = db.Column(db.String(20), nullable=False, default="New")  # New | Learning | Mastered
    due_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    last_reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="flashcards")
    subject = db.relationship("Subject")


class AttendanceRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_name = db.Column(db.String(120), nullable=False)
    attended_classes = db.Column(db.Integer, nullable=False, default=0)
    total_classes = db.Column(db.Integer, nullable=False, default=0)
    target_percent = db.Column(db.Integer, nullable=False, default=75)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User", back_populates="attendance_records")


class FormulaCard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    category = db.Column(db.String(60), nullable=False, default="General")
    title = db.Column(db.String(140), nullable=False)
    formula_text = db.Column(db.Text, nullable=False)
    explanation = db.Column(db.Text, nullable=False, default="")
    is_pinned = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="formula_cards")
    subject = db.relationship("Subject")


class DoubtSnap(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id", ondelete="SET NULL"), nullable=True)
    question_title = db.Column(db.String(160), nullable=False)
    question_note = db.Column(db.Text, nullable=False, default="")
    image_data = db.Column(db.Text, nullable=False, default="")
    detected_topic = db.Column(db.String(120), nullable=False, default="General")
    solution_steps_json = db.Column(db.Text, nullable=False, default="[]")
    final_answer = db.Column(db.Text, nullable=False, default="")
    concept_trick = db.Column(db.Text, nullable=False, default="")
    ai_source = db.Column(db.String(50), nullable=False, default="Smart Solver")
    mentor_name = db.Column(db.String(40), nullable=False, default="Deepali")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    user = db.relationship("User", back_populates="doubt_snaps")
    subject = db.relationship("Subject")
