import io
import json
import unittest
from unittest.mock import patch
from datetime import date, timedelta

from app import create_app
from blueprints.dashboard import dashboard_data
from blueprints.marks import category_for
from extensions import db
from models import (
    Mark, PaymentTransaction, StudyPlan, Subject, StickyNote, SubscriptionPlan,
    SupportTicket, SyllabusDocument, Task, TestAttempt, Topic, TopicMastery, User, UserSubscription,
)


class StudySphereFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-key-not-for-production",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "WTF_CSRF_ENABLED": False,
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            db.drop_all()
            db.create_all()
            from services.subscription_service import ensure_default_plans
            ensure_default_plans()
        self.csrf = self._csrf(self.client, "/register")
        response = self.client.post("/register", data={
            "csrf_token": self.csrf,
            "name": "Alex Student",
            "email": "alex@example.test",
            "password": "securepass123",
        })
        self.assertEqual(response.status_code, 302)

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def _csrf(self, client, path="/dashboard"):
        response = client.get(path)
        self.assertIn(response.status_code, (200, 302))
        with client.session_transaction() as state:
            return state.get("csrf_token")

    def _post(self, path, data, client=None):
        client = client or self.client
        token = self._csrf(client)
        return client.post(path, data={"csrf_token": token, **data}, follow_redirects=False)

    def _get_ids(self):
        with self.app.app_context():
            subject = Subject.query.filter_by(name="Algorithms").first()
            topic = Topic.query.filter_by(title="Graph traversal").first()
            mark = Mark.query.filter_by(topic_name="Graph traversal").first()
            plan = StudyPlan.query.filter_by(title="Practice graphs").first()
            note = StickyNote.query.filter_by(title="Remember").first()
            task = Task.query.filter_by(title="Solve exercises").first()
            return subject.id, topic.id, mark.id, plan.id, note.id, task.id

    def test_authenticated_pages_crud_reports_and_user_isolation(self):
        page_paths = [
            "/", "/dashboard", "/marks/", "/planner/", "/syllabus/", "/focus/",
            "/notes/", "/analytics/", "/reports/", "/profile",
        ]
        for path in page_paths:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)

        self.assertEqual(self._post("/syllabus/subjects/add", {
            "name": "Algorithms", "code": "CS303", "color": "#6366f1",
            "target_percentage": "80",
        }).status_code, 302)
        with self.app.app_context():
            user_id = User.query.filter_by(email="alex@example.test").first().id
            self.assertEqual(dashboard_data(user_id)["subjects"], 1)
        with self.app.app_context():
            subject_id = Subject.query.filter_by(name="Algorithms").first().id
        self.assertEqual(self._post("/syllabus/topics/add", {
            "subject_id": str(subject_id), "chapter_name": "Graphs",
            "title": "Graph traversal", "status": "Pending",
            "deadline": (date.today() + timedelta(days=5)).isoformat(),
        }).status_code, 302)
        with self.app.app_context():
            topic_id = Topic.query.filter_by(title="Graph traversal").first().id
        self.assertEqual(self._post("/marks/", {
            "subject_id": str(subject_id), "topic_name": "Graph traversal",
            "max_marks": "100", "obtained_marks": "35",
            "exam_date": date.today().isoformat(),
        }).status_code, 302)
        self.assertEqual(self._post("/planner/add", {
            "title": "Practice graphs", "subject_id": str(subject_id), "topic_id": str(topic_id),
            "scheduled_date": date.today().isoformat(), "start_time": "17:00",
            "duration_hours": "1", "priority": "High", "plan_type": "Daily",
        }).status_code, 302)
        self.assertEqual(self._post("/planner/add", {
            "title": "Reschedulable session", "subject_id": str(subject_id), "topic_id": str(topic_id),
            "scheduled_date": date.today().isoformat(), "start_time": "19:00",
            "duration_hours": "1", "priority": "Medium", "plan_type": "Daily",
        }).status_code, 302)
        self.assertEqual(self._post("/notes/notes/add", {
            "title": "Remember", "content": "Review BFS and DFS", "color": "#fef3c7",
        }).status_code, 302)
        self.assertEqual(self._post("/notes/tasks/add", {
            "title": "Solve exercises", "priority": "High", "due_date": date.today().isoformat(),
        }).status_code, 302)

        subject_id, topic_id, mark_id, plan_id, note_id, task_id = self._get_ids()
        with self.app.app_context():
            reschedule_id = StudyPlan.query.filter_by(title="Reschedulable session").first().id
        self.assertEqual(self._post("/syllabus/subjects/add", {
            "name": "Temporary subject", "code": "TMP", "color": "#10b981",
            "target_percentage": "70",
        }).status_code, 302)
        with self.app.app_context():
            temporary_subject_id = Subject.query.filter_by(name="Temporary subject").first().id
        self.assertEqual(self._post("/syllabus/topics/add", {
            "subject_id": str(temporary_subject_id), "chapter_name": "Temporary chapter",
            "title": "Temporary topic", "status": "Pending", "deadline": "",
        }).status_code, 302)
        self.assertEqual(self._post("/marks/", {
            "subject_id": str(temporary_subject_id), "topic_name": "Temporary topic",
            "max_marks": "10", "obtained_marks": "7", "exam_date": date.today().isoformat(),
        }).status_code, 302)
        self.assertEqual(self._post(f"/syllabus/subjects/{temporary_subject_id}/delete", {}).status_code, 302)
        with self.app.app_context():
            self.assertIsNone(Subject.query.filter_by(id=temporary_subject_id).first())
            self.assertIsNone(Topic.query.filter_by(title="Temporary topic").first())
            self.assertIsNone(Mark.query.filter_by(topic_name="Temporary topic").first())
        for path, data in [
            (f"/syllabus/topics/{topic_id}/edit", {
                "subject_id": str(subject_id), "chapter_name": "Graphs",
                "title": "Graph traversal", "status": "In Progress", "deadline": "",
            }),
            (f"/syllabus/subjects/{subject_id}/edit", {
                "name": "Algorithms & Data Structures", "code": "CS303",
                "color": "#10b981", "target_percentage": "82",
            }),
            (f"/marks/{mark_id}/edit", {
                "subject_id": str(subject_id), "topic_name": "Graph traversal",
                "max_marks": "100", "obtained_marks": "45",
                "exam_date": date.today().isoformat(),
            }),
            (f"/planner/{plan_id}/edit", {
                "title": "Practice graphs", "subject_id": str(subject_id), "topic_id": str(topic_id),
                "scheduled_date": date.today().isoformat(), "start_time": "18:00",
                "duration_hours": "1.5", "priority": "Medium", "plan_type": "Weekly",
            }),
            (f"/notes/notes/{note_id}/edit", {
                "title": "Remember", "content": "Review graph algorithms", "color": "#dbeafe",
            }),
            (f"/notes/tasks/{task_id}/edit", {
                "title": "Solve graph exercises", "priority": "Medium", "due_date": "",
            }),
        ]:
            self.assertEqual(self._post(path, data).status_code, 302, path)

        for path, data in [
            (f"/planner/{plan_id}/complete", {}),
            (f"/planner/{reschedule_id}/reschedule", {"scheduled_date": (date.today()+timedelta(days=2)).isoformat()}),
            (f"/notes/tasks/{task_id}/toggle", {}),
            ("/profile", {
                "name": "Alex Student", "course": "B.Tech CS", "semester": "Semester 5",
                "daily_study_goal_hours": "3.5", "daily_focus_goal_mins": "90",
            }),
            ("/planner/generate", {}),
        ]:
            response = self._post(path, data)
            self.assertEqual(response.status_code, 302, path)

        with self.app.app_context():
            self.assertEqual(Mark.query.first().category, "Average")
        focus_response = self._post("/focus/complete", {
            "mode": "Pomodoro", "duration_minutes": "25", "subject_id": str(subject_id),
        })
        self.assertEqual(focus_response.status_code, 200)
        self.assertEqual(focus_response.json["success"], True)
        self.assertEqual(self.client.get("/focus/").status_code, 200)
        self.assertEqual(self.client.get("/analytics/").status_code, 200)
        for report in ("academic", "weak-topics", "monthly", "weekly", "syllabus"):
            pdf = self.client.get(f"/reports/{report}.pdf")
            self.assertEqual(pdf.status_code, 200, report)
            self.assertEqual(pdf.mimetype, "application/pdf")
            self.assertTrue(pdf.data.startswith(b"%PDF"))

        # A second account cannot read or mutate the first account's records.
        other_client = self.app.test_client()
        token = self._csrf(other_client, "/register")
        self.assertEqual(other_client.post("/register", data={
            "csrf_token": token, "name": "Other User",
            "email": "other@example.test", "password": "securepass456",
        }).status_code, 302)
        unauthorized = self._post(f"/syllabus/subjects/{subject_id}/edit", {
            "name": "Hijacked subject", "code": "X", "color": "#6366f1",
            "target_percentage": "50",
        }, client=other_client)
        self.assertEqual(unauthorized.status_code, 404)
        unauthorized = self._post(f"/marks/{mark_id}/delete", {}, client=other_client)
        self.assertEqual(unauthorized.status_code, 404)

        for path in [
            f"/planner/{plan_id}/delete", f"/planner/{reschedule_id}/delete",
            f"/notes/notes/{note_id}/delete", f"/notes/tasks/{task_id}/delete",
            f"/marks/{mark_id}/delete", f"/syllabus/topics/{topic_id}/delete",
        ]:
            self.assertEqual(self._post(path, {}).status_code, 302, path)

    def test_csrf_required_for_mutations(self):
        response = self.client.post("/notes/tasks/add", data={"title": "No token"})
        self.assertEqual(response.status_code, 400)

    def test_score_classification_boundaries(self):
        self.assertEqual(category_for(0), "Weak")
        self.assertEqual(category_for(40), "Weak")
        self.assertEqual(category_for(41), "Average")
        self.assertEqual(category_for(70), "Average")
        self.assertEqual(category_for(71), "Strong")
        self.assertEqual(category_for(100), "Strong")

    def test_login_logout_and_protected_redirect(self):
        other = self.app.test_client()
        self.assertEqual(other.get("/dashboard").status_code, 302)
        token = self._csrf(other, "/login?next=https://example.invalid")
        login = other.post("/login?next=https://example.invalid", data={
            "csrf_token": token, "email": "alex@example.test", "password": "securepass123",
        })
        self.assertEqual(login.status_code, 302)
        self.assertEqual(login.headers["Location"], "/dashboard")
        self.assertEqual(other.get("/dashboard").status_code, 200)
        self.assertEqual(self._post("/logout", {}, client=other).status_code, 302)

    def test_ai_test_generator_evaluation_and_isolation(self):
        self.assertEqual(self.client.get("/tests/").status_code, 200)
        self.assertEqual(self._post("/syllabus/subjects/add", {
            "name": "DBMS", "code": "CS401", "color": "#6366f1", "target_percentage": "80",
        }).status_code, 302)
        with self.app.app_context():
            subject_id = Subject.query.filter_by(name="DBMS").first().id

        # Smart Syllabus Tracker import
        import_resp = self._post("/syllabus/import", {
            "subject_id": str(subject_id),
            "title": "DBMS Complete Syllabus",
            "syllabus_text": (
                "Unit 1: Database Fundamentals\n"
                "Chapter 1: ER Model\n"
                "- Entities and Attributes\n"
                "- Relational Schema\n"
                "Unit 2: Normalization & SQL\n"
                "- 1NF, 2NF, 3NF & BCNF\n"
                "- SQL Joins & Subqueries\n"
            ),
        })
        self.assertEqual(import_resp.status_code, 302)

        with self.app.app_context():
            self.assertEqual(SyllabusDocument.query.filter_by(subject_id=subject_id).count(), 1)
            imported_topic = Topic.query.filter_by(subject_id=subject_id, title="SQL Joins & Subqueries").first()
            self.assertIsNotNone(imported_topic)
            self.assertEqual(imported_topic.unit_name, "Unit 2: Normalization & SQL")
            imported_topic_id = imported_topic.id

        # Clicking a topic from the syllabus auto-generates a topic quiz
        topic_quiz_resp = self.client.get(f"/tests/topic/{imported_topic_id}", follow_redirects=False)
        self.assertEqual(topic_quiz_resp.status_code, 302)

        gen_resp = self._post("/tests/generate", {
            "subject_id": str(subject_id),
            "topic_id": str(imported_topic_id),
            "question_count": "10",
            "difficulty": "Medium",
            "question_type": "Mixed",
            "time_limit_minutes": "15",
        })
        self.assertEqual(gen_resp.status_code, 302)

        with self.app.app_context():
            attempt = TestAttempt.query.order_by(TestAttempt.id.desc()).first()
            self.assertIsNotNone(attempt)
            self.assertEqual(attempt.total_questions, 10)
            self.assertEqual(attempt.category, "In Progress")
            self.assertEqual(attempt.topic_id, imported_topic_id)
            questions = json.loads(attempt.questions_json)
            self.assertEqual(len(questions), 10)
            attempt_id = attempt.id

        self.assertEqual(self.client.get(f"/tests/{attempt_id}").status_code, 200)

        answers_payload = {"time_spent_seconds": "145"}
        for idx, q in enumerate(questions):
            if str(q.get("type", "")).lower() == "conceptual" or q.get("correct_index") is None:
                answers_payload[f"q_{q['id']}"] = "Normalization reduces redundancy and SQL joins combine related tables."
            else:
                c_idx = int(q["correct_index"])
                answers_payload[f"q_{q['id']}"] = str(c_idx if idx < 3 else (c_idx + 1) % 4)

        sub_resp = self._post(f"/tests/{attempt_id}/submit", answers_payload)
        self.assertEqual(sub_resp.status_code, 302)

        with self.app.app_context():
            evaluated = db.session.get(TestAttempt, attempt_id)
            self.assertEqual(evaluated.time_spent_seconds, 145)
            self.assertIn(evaluated.category, ("Weak", "Average", "Strong"))
            self.assertTrue(Mark.query.filter_by(subject_id=subject_id).count() >= 1)
            self.assertTrue(TopicMastery.query.filter_by(subject_id=subject_id).count() >= 1)

        result_page = self.client.get(f"/tests/{attempt_id}")
        self.assertEqual(result_page.status_code, 200)
        self.assertIn(b"Explanation:", result_page.data)

        # AI Smart Study Planner with available hours, exam date, and period
        self.assertEqual(self._post("/planner/generate", {
            "available_hours": "3.5",
            "exam_date": (date.today() + timedelta(days=14)).isoformat(),
            "period": "Weekly",
        }).status_code, 302)
        with self.app.app_context():
            self.assertTrue(StudyPlan.query.filter_by(subject_id=subject_id).count() >= 1)

        other = self.app.test_client()
        token = self._csrf(other, "/register")
        self.assertEqual(other.post("/register", data={
            "csrf_token": token, "name": "Other Tester",
            "email": "tester2@example.test", "password": "securepass789",
        }).status_code, 302)
        self.assertEqual(other.get(f"/tests/{attempt_id}").status_code, 404)
        self.assertEqual(self._post(f"/tests/{attempt_id}/submit", {}, client=other).status_code, 404)

    def test_profile_photo_upload_removal_and_login_email_trigger(self):
        tiny_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc````\x00\x00"
            b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        token = self._csrf(self.client, "/profile")
        resp = self.client.post(
            "/profile",
            data={
                "csrf_token": token,
                "email_login_alerts_present": "1",
                "email_login_alerts": "on",
                "name": "Alex Student",
                "course": "B.Tech CS",
                "semester": "Semester 6",
                "daily_study_goal_hours": "4",
                "daily_focus_goal_mins": "90",
                "avatar_file": (io.BytesIO(tiny_png), "avatar.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        with self.app.app_context():
            user = User.query.filter_by(email="alex@example.test").first()
            self.assertIsNotNone(user.avatar_data)
            self.assertTrue(user.avatar_data.startswith("data:image/png;base64,"))
            self.assertTrue(user.email_login_alerts)

        page = self.client.get("/profile")
        self.assertIn(b"data:image/png;base64,", page.data)

        # Remove photo and disable login email alerts
        resp = self._post("/profile", {
            "email_login_alerts_present": "1",
            "remove_avatar": "1",
            "name": "Alex Student",
            "course": "B.Tech CS",
            "semester": "Semester 6",
            "daily_study_goal_hours": "4",
            "daily_focus_goal_mins": "90",
        })
        self.assertEqual(resp.status_code, 302)
        with self.app.app_context():
            user = User.query.filter_by(email="alex@example.test").first()
            self.assertIsNone(user.avatar_data)
            self.assertFalse(user.email_login_alerts)
            user.email_login_alerts = True
            db.session.commit()

        # Verify login calls send_login_email when alerts are enabled
        with patch("blueprints.auth.send_login_email") as mock_send:
            other = self.app.test_client()
            login_token = self._csrf(other, "/login")
            login_resp = other.post("/login", data={
                "csrf_token": login_token,
                "email": "alex@example.test",
                "password": "securepass123",
            })
            self.assertEqual(login_resp.status_code, 302)
            self.assertEqual(mock_send.call_count, 1)

    def test_depali_ai_assistant_save_note_and_command_search(self):
        self.assertEqual(self.client.get("/assistant/").status_code, 200)
        token = self._csrf(self.client, "/assistant/")
        chat_resp = self.client.post(
            "/assistant/chat",
            json={"message": "Hi Depali, what should I study today?"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(chat_resp.status_code, 200)
        data = chat_resp.get_json()
        self.assertIn("Depali", data["reply"])
        self.assertIn("Depali", data["source"])

        hist = self.client.get("/assistant/history").get_json()
        self.assertEqual(len(hist["messages"]), 2)

        save_resp = self.client.post(
            "/assistant/save-note",
            json={"title": "Depali Plan", "content": data["reply"]},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(save_resp.status_code, 200)
        with self.app.app_context():
            self.assertIsNotNone(StickyNote.query.filter_by(title="Depali Plan").first())

        search_resp = self.client.get("/assistant/search?q=depali").get_json()
        self.assertTrue(any("Depali" in r["title"] for r in search_resp["results"]))

        clear_resp = self._post("/assistant/clear", {})
        self.assertEqual(clear_resp.status_code, 302)
        self.assertEqual(len(self.client.get("/assistant/history").get_json()["messages"]), 0)

    def test_subscription_razorpay_verification_webhook_entitlements_and_settings(self):
        import hashlib
        import hmac

        self.app.config["RAZORPAY_KEY_ID"] = "rzp_test_demo"
        self.app.config["RAZORPAY_KEY_SECRET"] = "rzp_test_secret_123"
        self.app.config["RAZORPAY_WEBHOOK_SECRET"] = "whsec_test_456"

        with self.app.app_context():
            free_p = SubscriptionPlan.query.filter_by(code="free").first()
            monthly_p = SubscriptionPlan.query.filter_by(code="monthly").first()
            yearly_p = SubscriptionPlan.query.filter_by(code="yearly").first()
            self.assertEqual(free_p.price, 0)
            self.assertEqual(monthly_p.price, 120)
            self.assertEqual(monthly_p.duration_days, 30)
            self.assertEqual(yearly_p.price, 600)
            self.assertEqual(yearly_p.duration_days, 365)

        self.assertEqual(self.client.get("/subscription/").status_code, 200)
        self.assertEqual(self.client.get("/settings").status_code, 200)
        self.assertEqual(self.client.get("/support").status_code, 200)
        self.assertEqual(self.client.get("/notifications").status_code, 200)

        # Free plan enforces max 3 subjects server-side
        for i in range(3):
            self.assertEqual(self._post("/syllabus/subjects/add", {
                "name": f"Sub {i+1}", "code": f"S{i+1}", "color": "#6366f1", "target_percentage": "75",
            }).status_code, 302)
        blocked = self._post("/syllabus/subjects/add", {
            "name": "Sub 4 Blocked", "code": "S4", "color": "#6366f1", "target_percentage": "75",
        })
        self.assertEqual(blocked.status_code, 302)
        self.assertIn("upgrade=1", blocked.headers["Location"])
        with self.app.app_context():
            self.assertEqual(Subject.query.count(), 3)

        # Create pending Razorpay order & verify invalid signature is rejected
        with self.app.app_context():
            user = User.query.filter_by(email="alex@example.test").first()
            yearly_p = SubscriptionPlan.query.filter_by(code="yearly").first()
            sub = UserSubscription(user_id=user.id, plan_id=yearly_p.id, status="PENDING")
            db.session.add(sub)
            db.session.flush()
            tx = PaymentTransaction(
                user_id=user.id, subscription_id=sub.id, gateway="razorpay",
                gateway_order_id="order_test_001", amount=600, currency="INR", status="PENDING",
            )
            db.session.add(tx)
            db.session.commit()
            tx_id = tx.id

        token = self._csrf(self.client, "/subscription/")
        bad_verify = self.client.post(
            "/subscription/verify-payment",
            json={"razorpay_order_id": "order_test_001", "razorpay_payment_id": "pay_001", "razorpay_signature": "invalid"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(bad_verify.status_code, 400)

        # Reset to pending & verify valid HMAC-SHA256 signature activates Yearly Pro
        with self.app.app_context():
            tx = db.session.get(PaymentTransaction, tx_id)
            tx.status = "PENDING"
            tx.subscription.status = "PENDING"
            db.session.commit()

        valid_sig = hmac.new(b"rzp_test_secret_123", b"order_test_001|pay_valid_001", hashlib.sha256).hexdigest()
        ok_verify = self.client.post(
            "/subscription/verify-payment",
            json={"razorpay_order_id": "order_test_001", "razorpay_payment_id": "pay_valid_001", "razorpay_signature": valid_sig},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(ok_verify.status_code, 200)
        self.assertTrue(ok_verify.get_json()["success"])

        # Idempotent duplicate webhook does not fail or double-activate
        wh_body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"order_id": "order_test_001", "id": "pay_valid_001"}}}}).encode()
        wh_sig = hmac.new(b"whsec_test_456", wh_body, hashlib.sha256).hexdigest()
        wh_resp = self.client.post("/subscription/webhook", data=wh_body, headers={"X-Razorpay-Signature": wh_sig})
        self.assertEqual(wh_resp.status_code, 200)

        # Invoice PDF works for verified PAID transaction
        inv_pdf = self.client.get(f"/subscription/invoice/{tx_id}.pdf")
        self.assertEqual(inv_pdf.status_code, 200)
        self.assertTrue(inv_pdf.data.startswith(b"%PDF"))

        # Premium user can now add a 4th subject
        self.assertEqual(self._post("/syllabus/subjects/add", {
            "name": "Sub 4 Unlocked", "code": "S4", "color": "#6366f1", "target_percentage": "75",
        }).status_code, 302)
        with self.app.app_context():
            self.assertEqual(Subject.query.count(), 4)

        # Support ticket creation
        self.assertEqual(self._post("/support", {
            "category": "Payment Issue", "subject": "Invoice question", "message": "Testing support ticket logging.",
        }).status_code, 302)
        with self.app.app_context():
            self.assertEqual(SupportTicket.query.count(), 1)

        # Cancel active membership
        self.assertEqual(self._post("/subscription/cancel", {}).status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.session.get(PaymentTransaction, tx_id).subscription.status, "CANCELLED")


if __name__ == "__main__":
    unittest.main()
