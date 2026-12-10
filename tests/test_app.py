import io
import json
import os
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
        # Keep automated tests fast & deterministic (offline fallback) without live Gemini network delays
        self._prev_gemini_key = os.environ.pop("GEMINI_API_KEY", None)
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
        if self._prev_gemini_key is not None:
            os.environ["GEMINI_API_KEY"] = self._prev_gemini_key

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
        for report in ("academic", "weak-topics"):
            pdf = self.client.get(f"/reports/{report}.pdf")
            self.assertEqual(pdf.status_code, 200, report)
            self.assertEqual(pdf.mimetype, "application/pdf")
            self.assertTrue(pdf.data.startswith(b"%PDF"))
        # 3rd PDF download on Free plan redirects to upgrade modal
        third_pdf = self.client.get("/reports/monthly.pdf", follow_redirects=False)
        self.assertEqual(third_pdf.status_code, 302)
        self.assertIn("upgrade=1", third_pdf.headers["Location"])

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
            json={"message": "Hi Deepali, what should I study today?"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(chat_resp.status_code, 200)
        data = chat_resp.get_json()
        self.assertIn("Deepali", data["reply"])
        self.assertIn("Deepali", data["source"])

        hist = self.client.get("/assistant/history").get_json()
        self.assertEqual(len(hist["messages"]), 2)

        save_resp = self.client.post(
            "/assistant/save-note",
            json={"title": "Deepali Plan", "content": data["reply"]},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(save_resp.status_code, 200)
        with self.app.app_context():
            self.assertIsNotNone(StickyNote.query.filter_by(title="Deepali Plan").first())

        search_resp = self.client.get("/assistant/search?q=deepali").get_json()
        self.assertTrue(any("Deepali" in r["title"] for r in search_resp["results"]))

        clear_resp = self._post("/assistant/clear", {})
        self.assertEqual(clear_resp.status_code, 302)
        self.assertEqual(len(self.client.get("/assistant/history").get_json()["messages"]), 0)

        # Switching active AI assistant to Rushda, Priyanka, Deepika works
        for key, expected_name in (("rushda", "Rushda"), ("priyanka", "Priyanka"), ("deepika", "Deepika"), ("depali", "Deepali")):
            sel = self.client.post(
                "/assistant/select",
                json={"assistant_key": key},
                headers={"X-CSRF-Token": token},
            )
            self.assertEqual(sel.status_code, 200)
            self.assertEqual(sel.get_json()["assistant"]["name"], expected_name)

        sel_rushda = self.client.post(
            "/assistant/select",
            json={"assistant_key": "rushda"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(sel_rushda.status_code, 200)
        rushda_chat = self.client.post(
            "/assistant/chat",
            json={"message": "Hi, who are you?"},
            headers={"X-CSRF-Token": token},
        ).get_json()
        self.assertIn("Rushda", rushda_chat["reply"])
        self.assertIn("Rushda", rushda_chat["source"])

    def test_subscription_upi_utr_verification_entitlements_and_settings(self):
        self.app.config["UPI_ID"] = "studysphere@okaxis"
        self.app.config["UPI_PAYEE_NAME"] = "StudySphere"
        self.app.config["ADMIN_EMAIL"] = "alex@example.test"

        with self.app.app_context():
            free_p = SubscriptionPlan.query.filter_by(code="free").first()
            monthly_p = SubscriptionPlan.query.filter_by(code="monthly").first()
            yearly_p = SubscriptionPlan.query.filter_by(code="yearly").first()
            self.assertEqual(free_p.price, 0)
            self.assertEqual(monthly_p.price, 120)
            self.assertEqual(monthly_p.duration_days, 30)
            self.assertEqual(yearly_p.price, 600)
            self.assertEqual(yearly_p.duration_days, 365)

        sub_page = self.client.get("/subscription/")
        self.assertEqual(sub_page.status_code, 200)
        self.assertIn(b"studysphere@okaxis", sub_page.data)
        self.assertNotIn(b"razorpay", sub_page.data.lower())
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

        # Invalid UTR is rejected
        token = self._csrf(self.client, "/subscription/")
        bad_utr = self.client.post(
            "/subscription/submit-utr",
            json={"plan_code": "yearly", "utr_number": "12345"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(bad_utr.status_code, 400)

        # Valid 12-digit UTR creates PENDING transaction
        ok_utr = self.client.post(
            "/subscription/submit-utr",
            json={"plan_code": "yearly", "utr_number": "434512345678", "payer_upi": "alex@okhdfcbank"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(ok_utr.status_code, 200)
        self.assertTrue(ok_utr.get_json()["success"])

        # Duplicate UTR is rejected
        dup_utr = self.client.post(
            "/subscription/submit-utr",
            json={"plan_code": "yearly", "utr_number": "434512345678"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(dup_utr.status_code, 400)

        with self.app.app_context():
            tx = PaymentTransaction.query.filter_by(gateway_payment_id="434512345678").first()
            self.assertIsNotNone(tx)
            self.assertEqual(tx.gateway, "upi")
            self.assertEqual(tx.status, "PENDING")
            tx_id = tx.id

        # Admin verifies UTR -> activates Yearly Pro
        verify_resp = self._post(f"/subscription/admin/verify/{tx_id}", {"action": "approve"})
        self.assertEqual(verify_resp.status_code, 302)
        with self.app.app_context():
            tx = db.session.get(PaymentTransaction, tx_id)
            self.assertEqual(tx.status, "PAID")
            self.assertEqual(tx.subscription.status, "ACTIVE")

        # Invoice PDF works for verified PAID UPI transaction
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
            "category": "Payment Issue", "subject": "UTR question", "message": "Testing support ticket logging.",
        }).status_code, 302)
        with self.app.app_context():
            self.assertEqual(SupportTicket.query.count(), 1)

        # Cancel active membership
        self.assertEqual(self._post("/subscription/cancel", {}).status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.session.get(PaymentTransaction, tx_id).subscription.status, "CANCELLED")

    def test_two_use_freemium_limits_and_pro_unlock(self):
        self.app.config["ADMIN_EMAIL"] = "alex@example.test"
        self.assertEqual(self._post("/syllabus/subjects/add", {
            "name": "Operating Systems", "code": "CS302", "color": "#6366f1", "target_percentage": "80",
        }).status_code, 302)
        with self.app.app_context():
            subject_id = Subject.query.filter_by(name="Operating Systems").first().id

        # 1. Smart Syllabus AI Import: 2 free uses allowed, 3rd triggers upgrade
        for idx in range(2):
            resp = self._post("/syllabus/import", {
                "subject_id": str(subject_id),
                "syllabus_text": f"Unit {idx + 1}: Core OS\n- Process Scheduling {idx + 1}\n- Deadlocks {idx + 1}",
            })
            self.assertEqual(resp.status_code, 302)
            self.assertNotIn("upgrade=1", resp.headers["Location"])
        third_import = self._post("/syllabus/import", {
            "subject_id": str(subject_id),
            "syllabus_text": "Unit 3: Memory\n- Paging",
        })
        self.assertEqual(third_import.status_code, 302)
        self.assertIn("upgrade=1", third_import.headers["Location"])

        # 2. AI Assistant Chat: 2 free messages allowed, 3rd returns 402 upgrade_required
        token = self._csrf(self.client, "/assistant/")
        for idx in range(2):
            chat_resp = self.client.post(
                "/assistant/chat",
                json={"message": f"Free question {idx + 1}"},
                headers={"X-CSRF-Token": token},
            )
            self.assertEqual(chat_resp.status_code, 200)
        third_chat = self.client.post(
            "/assistant/chat",
            json={"message": "Third question should prompt upgrade"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(third_chat.status_code, 402)
        self.assertTrue(third_chat.get_json()["upgrade_required"])

        # 3. AI Quiz Generator: 2 free quizzes allowed, 3rd redirects to upgrade
        for _ in range(2):
            q_resp = self._post("/tests/generate", {
                "subject_id": str(subject_id), "count": "5", "difficulty": "Easy", "question_type": "MCQ",
            })
            self.assertEqual(q_resp.status_code, 302)
            self.assertNotIn("upgrade=1", q_resp.headers["Location"])
        third_quiz = self._post("/tests/generate", {
            "subject_id": str(subject_id), "count": "5", "difficulty": "Easy", "question_type": "MCQ",
        })
        self.assertEqual(third_quiz.status_code, 302)
        self.assertIn("upgrade=1", third_quiz.headers["Location"])

        # 4. AI Study Plan Generator: 2 free plans allowed, 3rd redirects to upgrade
        for _ in range(2):
            p_resp = self._post("/planner/generate", {"available_hours": "2", "period": "Weekly"})
            self.assertEqual(p_resp.status_code, 302)
            self.assertNotIn("upgrade=1", p_resp.headers["Location"])
        third_plan = self._post("/planner/generate", {"available_hours": "2", "period": "Weekly"})
        self.assertEqual(third_plan.status_code, 302)
        self.assertIn("upgrade=1", third_plan.headers["Location"])

        # 5. PDF Reports: 2 free downloads allowed, 3rd redirects to upgrade
        for rep in ("academic", "syllabus"):
            r_resp = self.client.get(f"/reports/{rep}.pdf")
            self.assertEqual(r_resp.status_code, 200)
        third_rep = self.client.get("/reports/weekly.pdf", follow_redirects=False)
        self.assertEqual(third_rep.status_code, 302)
        self.assertIn("upgrade=1", third_rep.headers["Location"])

        # Activate Monthly Pro via UPI UTR + Admin Approval -> ALL 5 features unlock unlimited!
        sub_token = self._csrf(self.client, "/subscription/")
        utr_resp = self.client.post(
            "/subscription/submit-utr",
            json={"plan_code": "monthly", "utr_number": "556677889900"},
            headers={"X-CSRF-Token": sub_token},
        )
        self.assertEqual(utr_resp.status_code, 200)
        with self.app.app_context():
            tx_id = PaymentTransaction.query.filter_by(gateway_payment_id="556677889900").first().id
        self.assertEqual(self._post(f"/subscription/admin/verify/{tx_id}", {"action": "approve"}).status_code, 302)

        # Verify unlimited unlock across all 5 features
        pro_chat = self.client.post(
            "/assistant/chat",
            json={"message": "Unlimited Pro question!"},
            headers={"X-CSRF-Token": self._csrf(self.client, "/assistant/")},
        )
        self.assertEqual(pro_chat.status_code, 200)

        pro_quiz = self._post("/tests/generate", {
            "subject_id": str(subject_id), "count": "5", "difficulty": "Medium", "question_type": "MCQ",
        })
        self.assertEqual(pro_quiz.status_code, 302)
        self.assertNotIn("upgrade=1", pro_quiz.headers["Location"])

        pro_plan = self._post("/planner/generate", {"available_hours": "3", "period": "Daily"})
        self.assertEqual(pro_plan.status_code, 302)
        self.assertNotIn("upgrade=1", pro_plan.headers["Location"])

        pro_import = self._post("/syllabus/import", {
            "subject_id": str(subject_id),
            "syllabus_text": "Unit 4: Virtual Memory\n- Demand Paging",
        })
        self.assertEqual(pro_import.status_code, 302)
        self.assertNotIn("upgrade=1", pro_import.headers["Location"])

        for rep in ("academic", "weak-topics", "monthly", "weekly", "syllabus"):
            pro_pdf = self.client.get(f"/reports/{rep}.pdf")
            self.assertEqual(pro_pdf.status_code, 200, rep)
            self.assertTrue(pro_pdf.data.startswith(b"%PDF"))

    def test_ceo_admin_dashboard_and_exam_countdown(self):
        # 1. Exam Countdown set & clear on Dashboard
        target_exam = (date.today() + timedelta(days=12)).isoformat()
        set_resp = self._post("/exam-countdown", {
            "exam_name": "Semester Finals",
            "next_exam_date": target_exam,
        })
        self.assertEqual(set_resp.status_code, 302)
        dash_html = self.client.get("/dashboard").data
        self.assertIn(b"Semester Finals", dash_html)
        self.assertIn(b"12 days left", dash_html)

        clear_resp = self._post("/exam-countdown", {"clear": "1"})
        self.assertEqual(clear_resp.status_code, 302)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(email="alex@example.test").first().next_exam_date)

        # 2. Unauthenticated /admin/ redirects to dedicated /admin/login
        self.app.config["ADMIN_EMAIL"] = "ceo@studysphere.in"
        self.app.config["ADMIN_PASSWORD"] = "SuperSecretCEO#99"
        admin_client = self.app.test_client()
        redir = admin_client.get("/admin/", follow_redirects=False)
        self.assertEqual(redir.status_code, 302)
        self.assertIn("/admin/login", redir.headers["Location"])

        # Wrong email/password fails with 401
        login_csrf = self._csrf(admin_client, "/admin/login")
        bad_login = admin_client.post("/admin/login", data={
            "csrf_token": login_csrf,
            "email": "ceo@studysphere.in",
            "password": "wrongpassword",
        })
        self.assertEqual(bad_login.status_code, 401)

        # 3. Correct ADMIN_EMAIL + ADMIN_PASSWORD unlocks CEO Admin Dashboard
        ok_login = admin_client.post("/admin/login", data={
            "csrf_token": login_csrf,
            "email": "ceo@studysphere.in",
            "password": "SuperSecretCEO#99",
        }, follow_redirects=False)
        self.assertEqual(ok_login.status_code, 302)
        self.assertIn("/admin/", ok_login.headers["Location"])

        other = self.app.test_client()
        other_token = self._csrf(other, "/register")
        self.assertEqual(other.post("/register", data={
            "csrf_token": other_token,
            "name": "Priya Campus",
            "email": "priya@example.test",
            "password": "securepass123",
        }).status_code, 302)
        with self.app.app_context():
            priya_id = User.query.filter_by(email="priya@example.test").first().id

        # Priya submits UPI UTR & a support ticket
        priya_sub_token = self._csrf(other, "/subscription/")
        utr_res = other.post(
            "/subscription/submit-utr",
            json={"plan_code": "yearly", "utr_number": "998877665544"},
            headers={"X-CSRF-Token": priya_sub_token},
        )
        self.assertEqual(utr_res.status_code, 200)
        self.assertEqual(self._post("/support", {
            "category": "Billing",
            "subject": "Verify my UTR",
            "message": "Please activate my Yearly Pro plan.",
        }, client=other).status_code, 302)

        admin_page = admin_client.get("/admin/")
        self.assertEqual(admin_page.status_code, 200)
        self.assertIn(b"StudySphere Admin Dashboard", admin_page.data)
        self.assertIn(b"998877665544", admin_page.data)

        with self.app.app_context():
            tx_id = PaymentTransaction.query.filter_by(gateway_payment_id="998877665544").first().id
            ticket_id = SupportTicket.query.filter_by(subject="Verify my UTR").first().id

        # Approve UTR from CEO Admin
        admin_csrf = self._csrf(admin_client, "/admin/")
        self.assertEqual(admin_client.post(f"/admin/verify/{tx_id}", data={
            "csrf_token": admin_csrf, "action": "approve",
        }).status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.session.get(PaymentTransaction, tx_id).status, "PAID")

        # Revoke & Re-grant Pro from CEO Admin
        self.assertEqual(admin_client.post(f"/admin/users/{priya_id}/pro-toggle", data={
            "csrf_token": admin_csrf, "action": "revoke",
        }).status_code, 302)
        self.assertEqual(admin_client.post(f"/admin/users/{priya_id}/pro-toggle", data={
            "csrf_token": admin_csrf, "action": "grant",
        }).status_code, 302)
        with self.app.app_context():
            active_sub = UserSubscription.query.filter_by(user_id=priya_id, status="ACTIVE").first()
            self.assertIsNotNone(active_sub)

        # Resolve ticket from CEO Admin
        self.assertEqual(admin_client.post(f"/admin/tickets/{ticket_id}/resolve", data={
            "csrf_token": admin_csrf,
        }).status_code, 302)
        with self.app.app_context():
            self.assertEqual(db.session.get(SupportTicket, ticket_id).status, "Resolved")

        # Logout locks /admin/ again
        self.assertEqual(admin_client.post("/admin/logout", data={"csrf_token": admin_csrf}).status_code, 302)
        self.assertEqual(admin_client.get("/admin/", follow_redirects=False).status_code, 302)

    def test_ai_exam_pack_generation_pdf_export_save_note_and_limits(self):
        from models import ExamPack
        self.assertEqual(self.client.get("/exam-pack/").status_code, 200)

        # 1st free Exam Pack from pasted notes
        gen1 = self._post("/exam-pack/generate", {
            "title": "DBMS Normalization Pack",
            "doc_type": "Notes",
            "source_text": (
                "1NF removes repeating groups.\n"
                "2NF removes partial dependencies on composite primary keys.\n"
                "3NF removes transitive dependencies of non-prime attributes.\n"
                "BCNF requires every determinant to be a superkey."
            ),
        })
        self.assertEqual(gen1.status_code, 302)
        self.assertNotIn("upgrade=1", gen1.headers["Location"])
        with self.app.app_context():
            pack = ExamPack.query.filter_by(title="DBMS Normalization Pack").first()
            self.assertIsNotNone(pack)
            pack_id = pack.id

        view_page = self.client.get(f"/exam-pack/{pack_id}")
        self.assertEqual(view_page.status_code, 200)
        self.assertIn(b"1-Page High-Yield Cheat Sheet", view_page.data)

        # Download printable Exam Pack PDF
        pdf_resp = self.client.get(f"/exam-pack/{pack_id}/pdf")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.mimetype, "application/pdf")
        self.assertTrue(pdf_resp.data.startswith(b"%PDF"))

        # Save cheat sheet to Sticky Notes
        self.assertEqual(self._post(f"/exam-pack/{pack_id}/save-note", {}).status_code, 302)
        with self.app.app_context():
            self.assertIsNotNone(StickyNote.query.filter_by(title="Cheat Sheet: DBMS Normalization Pack").first())

        # 2nd free Exam Pack from uploaded .txt PYQ file
        token = self._csrf(self.client, "/exam-pack/")
        gen2 = self.client.post(
            "/exam-pack/generate",
            data={
                "csrf_token": token,
                "title": "OS PYQ 2025",
                "doc_type": "PYQ",
                "document_file": (
                    io.BytesIO(b"Q1. Explain Banker's Algorithm for deadlock avoidance.\nQ2. Compare Paging and Segmentation.\n"),
                    "os_pyq.txt",
                ),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(gen2.status_code, 302)
        self.assertNotIn("upgrade=1", gen2.headers["Location"])

        # 3rd Exam Pack on Free plan triggers upgrade modal
        gen3 = self._post("/exam-pack/generate", {
            "title": "Third Pack Blocked",
            "doc_type": "Notes",
            "source_text": "TCP three way handshake SYN SYN-ACK ACK congestion control slow start.",
        })
        self.assertEqual(gen3.status_code, 302)
        self.assertIn("upgrade=1", gen3.headers["Location"])

        # User isolation: another student cannot view/download/delete first student's pack
        other = self.app.test_client()
        other_token = self._csrf(other, "/register")
        self.assertEqual(other.post("/register", data={
            "csrf_token": other_token,
            "name": "Other Student",
            "email": "otherpack@example.test",
            "password": "securepass123",
        }).status_code, 302)
        self.assertEqual(other.get(f"/exam-pack/{pack_id}").status_code, 404)
        self.assertEqual(other.get(f"/exam-pack/{pack_id}/pdf").status_code, 404)

        # Owner can delete pack
        self.assertEqual(self._post(f"/exam-pack/{pack_id}/delete", {}).status_code, 302)
        with self.app.app_context():
            self.assertIsNone(db.session.get(ExamPack, pack_id))

    def test_referral_rewards_and_coupon_codes_flow(self):
        from models import CouponCode, ReferralLog
        from services.subscription_service import get_user_subscription_state

        # 1. Visit /subscription/ to generate Alex's unique referral code
        sub_page = self.client.get("/subscription/")
        self.assertEqual(sub_page.status_code, 200)
        with self.app.app_context():
            alex = User.query.filter_by(email="alex@example.test").first()
            self.assertTrue(bool(alex.referral_code))
            ref_code = alex.referral_code
            alex_id = alex.id

        # 2. New student signs up using Alex's referral code -> BOTH get 7 days Pro!
        friend_client = self.app.test_client()
        friend_csrf = self._csrf(friend_client, f"/register?ref={ref_code}")
        reg_resp = friend_client.post("/register", data={
            "csrf_token": friend_csrf,
            "name": "Rohan Friend",
            "email": "rohan@example.test",
            "password": "securepass123",
            "referral_code": ref_code,
        })
        self.assertEqual(reg_resp.status_code, 302)
        with self.app.app_context():
            rohan = User.query.filter_by(email="rohan@example.test").first()
            self.assertEqual(rohan.referred_by_id, alex_id)
            self.assertEqual(ReferralLog.query.filter_by(referrer_id=alex_id).count(), 1)
            self.assertTrue(get_user_subscription_state(alex_id)["is_premium"])
            self.assertTrue(get_user_subscription_state(rohan.id)["is_premium"])

        # 3. Admin creates a 20% promo coupon (EXAM20)
        self.app.config["ADMIN_EMAIL"] = "admin@studysphere.in"
        self.app.config["ADMIN_PASSWORD"] = "AdminPass#2026"
        admin_client = self.app.test_client()
        a_csrf = self._csrf(admin_client, "/admin/login")
        self.assertEqual(admin_client.post("/admin/login", data={
            "csrf_token": a_csrf,
            "email": "admin@studysphere.in",
            "password": "AdminPass#2026",
        }).status_code, 302)
        a_csrf = self._csrf(admin_client, "/admin/")
        self.assertEqual(admin_client.post("/admin/coupons/create", data={
            "csrf_token": a_csrf,
            "code": "EXAM20",
            "discount_type": "percent",
            "discount_value": "20",
            "applicable_plan": "yearly",
            "max_uses": "50",
        }).status_code, 302)
        with self.app.app_context():
            coupon = CouponCode.query.filter_by(code="EXAM20").first()
            self.assertIsNotNone(coupon)
            coupon_id = coupon.id

        # 4. Student validates EXAM20 on Yearly (₹600 -> 20% off = ₹480) and fails on Monthly
        sub_csrf = self._csrf(friend_client, "/subscription/")
        bad_plan = friend_client.post(
            "/subscription/apply-coupon",
            json={"plan_code": "monthly", "coupon_code": "EXAM20"},
            headers={"X-CSRF-Token": sub_csrf},
        )
        self.assertEqual(bad_plan.status_code, 400)

        ok_coupon = friend_client.post(
            "/subscription/apply-coupon",
            json={"plan_code": "yearly", "coupon_code": "EXAM20"},
            headers={"X-CSRF-Token": sub_csrf},
        )
        self.assertEqual(ok_coupon.status_code, 200)
        cdata = ok_coupon.get_json()
        self.assertTrue(cdata["valid"])
        self.assertEqual(cdata["discount"], 120)
        self.assertEqual(cdata["final_price"], 480)
        self.assertIn("am=480.00", cdata["intent"])

        # 5. Student submits UPI UTR with EXAM20 -> Transaction stores ₹480 & coupon metadata
        utr_res = friend_client.post(
            "/subscription/submit-utr",
            json={"plan_code": "yearly", "utr_number": "778899001122", "coupon_code": "EXAM20"},
            headers={"X-CSRF-Token": sub_csrf},
        )
        self.assertEqual(utr_res.status_code, 200)
        with self.app.app_context():
            tx = PaymentTransaction.query.filter_by(gateway_payment_id="778899001122").first()
            self.assertEqual(tx.amount, 480)
            self.assertEqual(tx.coupon_code, "EXAM20")
            self.assertEqual(tx.discount_amount, 120)
            self.assertEqual(db.session.get(CouponCode, coupon_id).used_count, 1)
            tx_id = tx.id

        # 6. Admin approves UTR, toggles coupon, and deletes coupon
        self.assertEqual(admin_client.post(f"/admin/verify/{tx_id}", data={
            "csrf_token": a_csrf, "action": "approve",
        }).status_code, 302)
        inv = friend_client.get(f"/subscription/invoice/{tx_id}.pdf")
        self.assertEqual(inv.status_code, 200)
        self.assertTrue(inv.data.startswith(b"%PDF"))

        self.assertEqual(admin_client.post(f"/admin/coupons/{coupon_id}/toggle", data={
            "csrf_token": a_csrf,
        }).status_code, 302)
        with self.app.app_context():
            self.assertFalse(db.session.get(CouponCode, coupon_id).is_active)

        self.assertEqual(admin_client.post(f"/admin/coupons/{coupon_id}/delete", data={
            "csrf_token": a_csrf,
        }).status_code, 302)
        with self.app.app_context():
            self.assertIsNone(db.session.get(CouponCode, coupon_id))

    def test_ai_flashcards_spaced_repetition_and_limits(self):
        from models import Flashcard
        self.assertEqual(self.client.get("/flashcards/").status_code, 200)

        # 1. Manual flashcard add (always free)
        add_resp = self._post("/flashcards/add", {
            "deck_name": "DBMS Core",
            "front": "What is a Foreign Key?",
            "back": "A column that references the primary key of another table to maintain referential integrity.",
            "hint": "Links two tables",
        })
        self.assertEqual(add_resp.status_code, 302)
        with self.app.app_context():
            manual_card = Flashcard.query.filter_by(front="What is a Foreign Key?").first()
            self.assertIsNotNone(manual_card)
            manual_id = manual_card.id

        # 2. Spaced repetition review (again -> Learning/today, easy -> Mastered/+4 days)
        token = self._csrf(self.client, "/flashcards/")
        again_res = self.client.post(
            f"/flashcards/{manual_id}/review",
            json={"rating": "again"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(again_res.status_code, 200)
        self.assertEqual(again_res.get_json()["mastery_level"], "Learning")

        easy_res = self.client.post(
            f"/flashcards/{manual_id}/review",
            json={"rating": "easy"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(easy_res.status_code, 200)
        self.assertEqual(easy_res.get_json()["mastery_level"], "Mastered")
        self.assertGreaterEqual(easy_res.get_json()["interval_days"], 4)

        # 3. AI Flashcards generation: 2 free tries allowed, 3rd triggers upgrade
        for i in range(2):
            gen_resp = self._post("/flashcards/generate", {
                "deck_name": f"OS Deck {i + 1}",
                "source_text": "Mutex: Binary lock for mutual exclusion.\nSemaphore: Signaling counter for synchronization.",
                "count": "4",
            })
            self.assertEqual(gen_resp.status_code, 302)
            self.assertNotIn("upgrade=1", gen_resp.headers["Location"])

        third_gen = self._post("/flashcards/generate", {
            "deck_name": "Blocked 3rd Deck",
            "source_text": "TCP vs UDP differences.",
            "count": "4",
        })
        self.assertEqual(third_gen.status_code, 302)
        self.assertIn("upgrade=1", third_gen.headers["Location"])

        # 4. User isolation & delete
        other = self.app.test_client()
        other_csrf = self._csrf(other, "/register")
        self.assertEqual(other.post("/register", data={
            "csrf_token": other_csrf,
            "name": "Other Flash",
            "email": "otherflash@example.test",
            "password": "securepass123",
        }).status_code, 302)
        self.assertEqual(self._post(f"/flashcards/{manual_id}/delete", {}, client=other).status_code, 404)
        self.assertEqual(self._post(f"/flashcards/{manual_id}/delete", {}).status_code, 302)
        with self.app.app_context():
            self.assertIsNone(db.session.get(Flashcard, manual_id))

    def test_leaderboard_calculators_and_formula_vault(self):
        from models import AttendanceRecord, FormulaCard

        # 1. Campus Leaderboard & Weekly Challenges
        lb_resp = self.client.get("/leaderboard/")
        self.assertEqual(lb_resp.status_code, 200)
        self.assertIn(b"Campus Leaderboard", lb_resp.data)
        self.assertIn(b"Alex Student", lb_resp.data)

        # 2. 75% Attendance & CGPA Calculator
        self.assertEqual(self.client.get("/calculators/").status_code, 200)
        self.assertEqual(self._post("/calculators/attendance/add", {
            "subject_name": "Computer Networks",
            "attended_classes": "15",
            "total_classes": "20",
            "target_percent": "75",
        }).status_code, 302)
        with self.app.app_context():
            rec = AttendanceRecord.query.filter_by(subject_name="Computer Networks").first()
            self.assertIsNotNone(rec)
            rec_id = rec.id
        self.assertEqual(self._post(f"/calculators/attendance/{rec_id}/mark", {"action": "present"}).status_code, 302)
        self.assertEqual(self._post(f"/calculators/attendance/{rec_id}/mark", {"action": "absent"}).status_code, 302)
        with self.app.app_context():
            updated = db.session.get(AttendanceRecord, rec_id)
            self.assertEqual(updated.attended_classes, 16)
            self.assertEqual(updated.total_classes, 22)
        self.assertEqual(self._post(f"/calculators/attendance/{rec_id}/delete", {}).status_code, 302)
        with self.app.app_context():
            self.assertIsNone(db.session.get(AttendanceRecord, rec_id))

        # 3. Formula & Quick Revision Vault
        self.assertEqual(self.client.get("/formulas/").status_code, 200)
        self.assertEqual(self._post("/formulas/add", {
            "category": "DSA",
            "title": "Binary Search Complexity",
            "formula_text": "T(n) = T(n/2) + O(1) = O(log n)",
            "explanation": "Requires a sorted array.",
            "is_pinned": "1",
        }).status_code, 302)
        with self.app.app_context():
            fcard = FormulaCard.query.filter_by(title="Binary Search Complexity").first()
            self.assertIsNotNone(fcard)
            self.assertTrue(fcard.is_pinned)
            fcard_id = fcard.id
        self.assertEqual(self._post(f"/formulas/{fcard_id}/pin", {}).status_code, 302)
        with self.app.app_context():
            self.assertFalse(db.session.get(FormulaCard, fcard_id).is_pinned)
        self.assertEqual(self._post(f"/formulas/{fcard_id}/delete", {}).status_code, 302)
        with self.app.app_context():
            self.assertIsNone(db.session.get(FormulaCard, fcard_id))

    def test_ai_doubt_snap_upload_solve_save_and_limits(self):
        from models import DoubtSnap
        self.assertEqual(self.client.get("/doubt-snap/").status_code, 200)

        tiny_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc````\x00\x00"
            b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        token = self._csrf(self.client, "/doubt-snap/")
        s1 = self.client.post(
            "/doubt-snap/solve",
            data={
                "csrf_token": token,
                "question_note": "Solve integral of x*e^x dx",
                "doubt_image": (io.BytesIO(tiny_png), "calc_q.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(s1.status_code, 302)
        self.assertNotIn("upgrade=1", s1.headers["Location"])
        with self.app.app_context():
            snap = DoubtSnap.query.order_by(DoubtSnap.id.desc()).first()
            self.assertIsNotNone(snap)
            self.assertTrue(snap.image_data.startswith("data:image/png;base64,"))
            snap_id = snap.id

        view_resp = self.client.get(f"/doubt-snap/{snap_id}")
        self.assertEqual(view_resp.status_code, 200)
        self.assertIn(b"Step-by-Step Solution", view_resp.data)

        self.assertEqual(self._post(f"/doubt-snap/{snap_id}/save-note", {}).status_code, 302)
        with self.app.app_context():
            self.assertTrue(StickyNote.query.filter(StickyNote.title.like("Doubt:%")).count() >= 1)

        s2 = self._post("/doubt-snap/solve", {"question_note": "Find eigenvalues of 2x2 matrix"})
        self.assertEqual(s2.status_code, 302)
        self.assertNotIn("upgrade=1", s2.headers["Location"])

        s3 = self._post("/doubt-snap/solve", {"question_note": "Third doubt blocked on free plan"})
        self.assertEqual(s3.status_code, 302)
        self.assertIn("upgrade=1", s3.headers["Location"])

        self.assertEqual(self._post(f"/doubt-snap/{snap_id}/delete", {}).status_code, 302)
        with self.app.app_context():
            self.assertIsNone(db.session.get(DoubtSnap, snap_id))

    def test_pwa_manifest_and_service_worker(self):
        m_resp = self.client.get("/manifest.json")
        self.assertEqual(m_resp.status_code, 200)
        manifest = json.loads(m_resp.data.decode("utf-8"))
        self.assertEqual(manifest["short_name"], "StudySphere")
        self.assertEqual(manifest["display"], "standalone")

        sw_resp = self.client.get("/sw.js")
        self.assertEqual(sw_resp.status_code, 200)
        self.assertEqual(sw_resp.headers.get("Service-Worker-Allowed"), "/")
        self.assertIn(b"CACHE_NAME", sw_resp.data)


if __name__ == "__main__":
    unittest.main()
