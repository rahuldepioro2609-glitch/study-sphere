"""Load a reusable B.Tech CS demo account and study data."""

from datetime import date, datetime, time, timedelta, timezone

from app import app
from extensions import db
from models import FocusSession, Mark, StickyNote, StudyPlan, Subject, Task, Topic, User


SUBJECTS = [
    ("Database Management Systems", "CS301", "#6366f1"),
    ("Operating Systems", "CS302", "#10b981"),
    ("Data Structures & Algorithms", "CS303", "#f59e0b"),
    ("Computer Networks", "CS304", "#ec4899"),
    ("Linear Algebra", "MA201", "#14b8a6"),
]


def seed_demo():
    with app.app_context():
        user = User.query.filter_by(email="demo@studysphere.app").first()
        if user:
            print("Demo account already exists; no changes made.")
            return
        user = User(
            name="Rahul Dhakad",
            email="demo@studysphere.app",
            course="B.Tech Computer Science",
            semester="Semester 4",
            daily_study_goal_hours=3,
            daily_focus_goal_mins=75,
        )
        user.set_password("StudySphere123!")
        db.session.add(user)
        db.session.flush()
        today = date.today()
        topics_by_subject = [
            [("Relational Model", "Keys and constraints", 81), ("Normalization", "Functional dependencies", 36), ("SQL", "Joins and aggregation", 67)],
            [("Process Management", "Scheduling algorithms", 72), ("Memory Management", "Virtual memory", 48), ("Concurrency", "Semaphores", 38)],
            [("Arrays & Strings", "Two pointers", 78), ("Trees", "Binary search trees", 64), ("Graphs", "BFS and DFS", 42)],
            [("Network Layer", "Routing protocols", 69), ("Transport Layer", "TCP congestion control", 56), ("Application Layer", "DNS and HTTP", 84)],
            [("Vector Spaces", "Basis and dimension", 76), ("Eigenvalues", "Characteristic equations", 61), ("Linear Systems", "Gaussian elimination", 89)],
        ]
        for s_index, (name, code, color) in enumerate(SUBJECTS):
            subject = Subject(
                user_id=user.id, name=name, code=code, color=color,
                target_percentage=75,
            )
            db.session.add(subject)
            db.session.flush()
            for t_index, (chapter, title, score) in enumerate(topics_by_subject[s_index]):
                completed = (s_index + t_index) % 3 == 0
                topic = Topic(
                    user_id=user.id, subject_id=subject.id, chapter_name=chapter,
                    title=title,
                    status="Completed" if completed else ("In Progress" if t_index == 1 else "Pending"),
                    deadline=today + timedelta(days=4 + s_index + t_index),
                    revision_count=2 if completed else 0,
                    last_revised_at=datetime.now(timezone.utc) - timedelta(days=2) if completed else None,
                )
                db.session.add(topic)
                db.session.add(Mark(
                    user_id=user.id, subject_id=subject.id, topic_name=title,
                    max_marks=100, obtained_marks=score, percentage=score,
                    category="Weak" if score <= 40 else ("Average" if score <= 70 else "Strong"),
                    exam_date=today - timedelta(days=(s_index * 3 + t_index * 2 + 1)),
                ))
                if t_index < 2:
                    db.session.add(StudyPlan(
                        user_id=user.id, subject_id=subject.id, topic_id=topic.id,
                        title=f"Review: {title}", plan_type="Weekly",
                        scheduled_date=today if t_index == 0 else today + timedelta(days=1),
                        start_time=time(17 + t_index, 0), duration_hours=1,
                        priority="High" if score <= 40 else "Medium",
                    ))
        for title, priority, offset in [
            ("Revise normalization forms", "High", 0),
            ("Solve 15 graph problems", "Medium", 0),
            ("Review TCP congestion notes", "Low", 1),
        ]:
            db.session.add(Task(user_id=user.id, title=title, priority=priority, due_date=today + timedelta(days=offset)))
        db.session.add_all([
            StickyNote(user_id=user.id, title="Exam prep", content="Revisit weak topics and use active recall.", color="#fef3c7"),
            StickyNote(user_id=user.id, title="Small wins", content="One focused session is better than a perfect plan.", color="#dbeafe"),
        ])
        for offset, mode, minutes in [
            (0, "Pomodoro", 25), (1, "Deep Focus", 50), (2, "Pomodoro", 25),
            (4, "Custom", 35), (5, "Pomodoro", 25), (7, "Deep Focus", 50),
        ]:
            db.session.add(FocusSession(
                user_id=user.id, mode=mode, duration_minutes=minutes,
                tree_stage=min(4, minutes // 10), completed=True,
                completed_at=datetime.now(timezone.utc) - timedelta(days=offset),
            ))
        user.streak_count = 3
        user.last_active_date = today
        db.session.commit()
        print("StudySphere demo data created.")
        print("Email: demo@studysphere.app")
        print("Password: StudySphere123!")


if __name__ == "__main__":
    seed_demo()
