import json
import os
import random
import re
import urllib.error
import urllib.request
from datetime import date, timedelta

from services.question_bank import DEMO_BANK, _match_bank_key


def _gemini_key():
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _gemini_model():
    return os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"


def _ssl_context():
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _gemini_endpoint(model=None):
    chosen = model or _gemini_model()
    return f"https://generativelanguage.googleapis.com/v1beta/models/{chosen}:generateContent"


def _gemini_headers(api_key):
    return {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }


def _candidate_models():
    primary = _gemini_model()
    models = [primary, "gemini-3.5-flash-lite", "gemini-3.8-flash"]
    return list(dict.fromkeys(m for m in models if m))


def _call_gemini_json(prompt, timeout=18):
    api_key = _gemini_key()
    if not api_key:
        return None
    payload = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }).encode("utf-8")
    ctx = _ssl_context()
    headers = _gemini_headers(api_key)
    for model in _candidate_models():
        url = _gemini_endpoint(model)
        req = urllib.request.Request(url, data=payload, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")[:200]
            print(f"[Gemini JSON Error] model={model} status={exc.code} body={body}", flush=True)
            if exc.code in (404, 429, 500, 503):
                continue
            return None
        except (TimeoutError, OSError, urllib.error.URLError) as exc:
            print(f"[Gemini JSON Timeout/Network] model={model} err={exc}", flush=True)
            continue
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            print(f"[Gemini JSON Error] model={model} err={exc}", flush=True)
            return None
    return None


def parse_syllabus_text(subject_name, raw_text):
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return [], "Auto Parser"

    prompt = (
        f"Parse this university syllabus for '{subject_name}' into structured units, chapters, and topics.\n"
        "Return ONLY a JSON array of objects with keys: "
        '"unit" (e.g. "Unit 1: Relational Model"), "chapter" (short chapter name), '
        'and "topics" (non-empty array of concise topic strings).\n\n'
        f"Syllabus text:\n{cleaned[:8000]}"
    )
    ai_data = _call_gemini_json(prompt, timeout=18)
    if isinstance(ai_data, list) and ai_data:
        normalized = []
        for idx, item in enumerate(ai_data, start=1):
            unit = str(item.get("unit") or f"Unit {idx}").strip()[:120]
            chapter = str(item.get("chapter") or unit).strip()[:120]
            topics = [str(t).strip()[:160] for t in (item.get("topics") or []) if str(t).strip()]
            if topics:
                normalized.append({"unit": unit, "chapter": chapter, "topics": topics})
        if normalized:
            return normalized, "Google Gemini AI"

    # Deterministic structured syllabus parser fallback
    units = []
    current_unit = "Unit 1"
    current_chapter = f"{subject_name} Core"
    current_topics = []

    def _flush():
        if current_topics:
            units.append({
                "unit": current_unit[:120],
                "chapter": current_chapter[:120],
                "topics": list(dict.fromkeys(current_topics)),
            })

    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        unit_match = re.match(r"^(?:unit|module|section)\s*[-:#]?\s*([0-9ivx]+)?\s*[:.\-]?\s*(.*)$", line, re.I)
        chap_match = re.match(r"^(?:chapter|ch\.?)\s*[-:#]?\s*([0-9ivx]+)?\s*[:.\-]?\s*(.*)$", line, re.I)
        if unit_match:
            _flush()
            current_topics = []
            num, title = unit_match.group(1) or str(len(units) + 1), (unit_match.group(2) or "").strip()
            current_unit = f"Unit {num}" + (f": {title}" if title else "")
            current_chapter = title or current_unit
            continue
        if chap_match:
            _flush()
            current_topics = []
            num, title = chap_match.group(1) or "1", (chap_match.group(2) or "").strip()
            current_chapter = title or f"Chapter {num}"
            continue

        # Strip bullet / numbering prefixes
        item_line = re.sub(r"^(?:[-*•]+|\d+[.)])\s*", "", line).strip()
        if ":" in item_line and len(item_line.split(":", 1)[0]) <= 50 and "," in item_line.split(":", 1)[1]:
            sub_chap, rest = item_line.split(":", 1)
            _flush()
            current_topics = []
            current_chapter = sub_chap.strip()[:120]
            parts = [p.strip(" .;:-") for p in re.split(r"[,;]", rest) if p.strip(" .;:-")]
            current_topics.extend(p[:160] for p in parts)
        elif "," in item_line or ";" in item_line:
            parts = [p.strip(" .;:-") for p in re.split(r"[,;]", item_line) if p.strip(" .;:-")]
            current_topics.extend(p[:160] for p in parts)
        else:
            current_topics.append(item_line[:160])

    _flush()
    if not units:
        units = [{"unit": "Unit 1", "chapter": subject_name[:120], "topics": [cleaned[:160]]}]
    return units, "Auto Parser"


def _build_conceptual_question(idx, subject_name, topic, difficulty):
    prompts = [
        (
            f"Explain the core principle behind '{topic}' in {subject_name} and give one practical example.",
            f"{topic} in {subject_name} works by structuring core rules and trade-offs; a practical example demonstrates how it prevents errors or improves efficiency.",
            [w.lower() for w in re.findall(r"[A-Za-z]{4,}", topic)][:4] or [subject_name.lower()],
        ),
        (
            f"Compare a common mistake students make in '{topic}' ({subject_name}) with the correct approach.",
            f"A common mistake in {topic} is overlooking edge cases or constraints; the correct approach verifies preconditions step by step.",
            [w.lower() for w in re.findall(r"[A-Za-z]{4,}", topic)][:4] or ["approach", "constraint"],
        ),
        (
            f"Why is '{topic}' important in {subject_name}, and when should it be applied?",
            f"{topic} is essential in {subject_name} for reliability, correctness, and performance when solving real-world problems.",
            [w.lower() for w in re.findall(r"[A-Za-z]{4,}", topic)][:4] or ["performance", "correctness"],
        ),
    ]
    q_text, model_ans, keywords = prompts[idx % len(prompts)]
    return {
        "id": idx,
        "type": "conceptual",
        "topic": topic,
        "difficulty": difficulty,
        "question": q_text,
        "options": [],
        "correct_index": None,
        "model_answer": model_ans,
        "keywords": keywords,
        "explanation": f"Key concept ({difficulty}): {model_ans}",
    }


def _fallback_quiz(subject_name, topic_name, count, difficulty, question_type, syllabus_topics, exclude_questions):
    exclude_set = {q.strip().lower() for q in (exclude_questions or []) if q}
    bank_key = _match_bank_key(subject_name)
    pool = []
    if bank_key and bank_key in DEMO_BANK:
        pool = list(DEMO_BANK[bank_key])
        if topic_name:
            t_low = topic_name.lower()
            matching = [q for q in pool if t_low in q["topic"].lower() or t_low in q["question"].lower()]
            others = [q for q in pool if q not in matching]
            random.shuffle(matching)
            random.shuffle(others)
            pool = matching + others
        else:
            random.shuffle(pool)

    # Filter out previously asked questions first when enough remain
    fresh_pool = [q for q in pool if q["question"].strip().lower() not in exclude_set]
    if len(fresh_pool) >= count:
        pool = fresh_pool

    topics_list = [topic_name] if topic_name else ([t for t in (syllabus_topics or []) if t] or [f"{subject_name} Core"])
    questions = []
    mcq_target = count if question_type == "MCQ" else (0 if question_type == "Conceptual" else max(1, round(count * 0.7)))

    for i in range(count):
        t_label = topic_name or topics_list[i % len(topics_list)]
        if i >= mcq_target:
            questions.append(_build_conceptual_question(i + 1, subject_name, t_label, difficulty))
            continue

        if i < len(pool) and (not topic_name or topic_name.lower() in pool[i]["topic"].lower() or bank_key):
            item = pool[i]
            questions.append({
                "id": i + 1,
                "type": "mcq",
                "topic": topic_name or item["topic"],
                "difficulty": difficulty,
                "question": item["question"],
                "options": list(item["options"]),
                "correct_index": item["correct_index"],
                "model_answer": item["options"][item["correct_index"]],
                "keywords": [],
                "explanation": item["explanation"],
            })
        else:
            # Synthesize a topic-specific MCQ so custom subjects & 20-question quizzes always succeed
            variant = (i // max(len(topics_list), 1)) + 1
            questions.append({
                "id": i + 1,
                "type": "mcq",
                "topic": t_label,
                "difficulty": difficulty,
                "question": f"[{difficulty} · Set {variant}] Which statement best describes '{t_label}' in {subject_name}?",
                "options": [
                    f"It defines core principles, rules, and problem-solving methods for {t_label}.",
                    f"It is an unrelated hardware driver outside {subject_name}.",
                    f"It only applies when {subject_name} has zero constraints.",
                    "It replaces all foundational concepts without verification.",
                ],
                "correct_index": 0,
                "model_answer": f"It defines core principles, rules, and problem-solving methods for {t_label}.",
                "keywords": [],
                "explanation": f"In {subject_name}, '{t_label}' focuses on structured principles and verified problem-solving.",
            })
    return questions, "Smart Fallback Bank"


def generate_topic_quiz(
    subject_name,
    topic_name=None,
    count=10,
    difficulty="Medium",
    question_type="Mixed",
    syllabus_topics=None,
    exclude_questions=None,
):
    count = count if count in (5, 10, 20) else 10
    difficulty = difficulty if difficulty in ("Easy", "Medium", "Hard") else "Medium"
    question_type = question_type if question_type in ("MCQ", "Conceptual", "Mixed") else "Mixed"

    focus_desc = f"focused specifically on the topic '{topic_name}'" if topic_name else (
        f"covering topics such as {', '.join((syllabus_topics or [])[:8]) or 'core syllabus concepts'}"
    )
    avoid_text = ""
    if exclude_questions:
        avoid_sample = "; ".join(q[:90] for q in exclude_questions[:10])
        avoid_text = f" Do NOT repeat or paraphrase these previously asked questions: {avoid_sample}."

    type_instruction = (
        "All questions must have type 'mcq' with 4 options and correct_index 0-3."
        if question_type == "MCQ"
        else "All questions must have type 'conceptual' (short-answer conceptual questions with options=[], correct_index=null, model_answer, and keywords array)."
        if question_type == "Conceptual"
        else "Include roughly 70% 'mcq' (4 options, correct_index 0-3) and 30% 'conceptual' (options=[], correct_index=null, model_answer, keywords array)."
    )

    prompt = (
        f"Generate exactly {count} {difficulty}-difficulty university exam questions for '{subject_name}', {focus_desc}. "
        f"{type_instruction}{avoid_text} "
        "Return ONLY a JSON array of objects, each with keys: "
        '"type" ("mcq" or "conceptual"), "topic" (string), "question" (string), '
        '"options" (array of 4 strings for mcq, [] for conceptual), '
        '"correct_index" (0-3 for mcq, null for conceptual), '
        '"model_answer" (concise ideal answer string), '
        '"keywords" (array of 3-5 lowercase key concept words), '
        '"explanation" (clear 1-2 sentence explanation).'
    )

    ai_items = _call_gemini_json(prompt, timeout=22)
    if isinstance(ai_items, list) and len(ai_items) >= count:
        normalized = []
        valid = True
        for idx, item in enumerate(ai_items[:count], start=1):
            q_type = str(item.get("type") or "mcq").lower()
            q_text = str(item.get("question") or "").strip()
            if not q_text:
                valid = False
                break
            if q_type == "conceptual":
                normalized.append({
                    "id": idx,
                    "type": "conceptual",
                    "topic": str(item.get("topic") or topic_name or subject_name)[:80],
                    "difficulty": difficulty,
                    "question": q_text,
                    "options": [],
                    "correct_index": None,
                    "model_answer": str(item.get("model_answer") or item.get("explanation") or "").strip(),
                    "keywords": [str(k).lower() for k in (item.get("keywords") or []) if str(k).strip()],
                    "explanation": str(item.get("explanation") or item.get("model_answer") or "").strip(),
                })
            else:
                opts = item.get("options") or []
                try:
                    c_idx = int(item.get("correct_index"))
                except (TypeError, ValueError):
                    valid = False
                    break
                if len(opts) != 4 or not (0 <= c_idx <= 3):
                    valid = False
                    break
                normalized.append({
                    "id": idx,
                    "type": "mcq",
                    "topic": str(item.get("topic") or topic_name or subject_name)[:80],
                    "difficulty": difficulty,
                    "question": q_text,
                    "options": [str(o) for o in opts],
                    "correct_index": c_idx,
                    "model_answer": str(opts[c_idx]),
                    "keywords": [],
                    "explanation": str(item.get("explanation") or "Review this concept in your notes.").strip(),
                })
        if valid and len(normalized) == count:
            return normalized, "Google Gemini AI"

    return _fallback_quiz(
        subject_name, topic_name, count, difficulty, question_type, syllabus_topics, exclude_questions
    )


def evaluate_conceptual_answer(question_obj, user_text):
    answer = (user_text or "").strip()
    if not answer:
        return False, "No answer submitted."

    keywords = [k.lower() for k in (question_obj.get("keywords") or []) if k]
    ans_low = answer.lower()
    hits = sum(1 for kw in keywords if kw in ans_low)
    if len(answer.split()) >= 5 and (not keywords or hits >= 1):
        return True, "Good conceptual explanation covering key ideas."
    if keywords and hits >= 1:
        return True, "Matched key concept terms."
    return False, f"Answer was too brief or missed core concepts ({', '.join(keywords[:3]) or 'key principles'})."


def generate_ai_recommendations(masteries, attempts, marks):
    if not masteries and not attempts and not marks:
        return [
            "Upload or paste a syllabus in Syllabus Tracker, then click any topic to launch an AI quiz.",
            "Take a 5 or 10-question quiz so StudySphere can detect your weak and strong topics.",
        ]

    summary_lines = []
    for m in masteries[:10]:
        summary_lines.append(
            f"- {m.subject_name} / {m.topic_name}: {m.accuracy:.0f}% accuracy ({m.status}, {m.attempts_count} attempts, last={m.last_score:.0f}%, prev={m.previous_score if m.previous_score is not None else 'N/A'})"
        )
    if summary_lines and _gemini_key():
        prompt = (
            "Based on this student's topic-wise quiz performance, return ONLY a JSON array of 4 concise, "
            "personalized study recommendations (each 1 sentence, naming specific topics or subjects):\n"
            + "\n".join(summary_lines)
        )
        ai_recs = _call_gemini_json(prompt, timeout=12)
        if isinstance(ai_recs, list) and ai_recs:
            return [str(r).strip() for r in ai_recs[:5] if str(r).strip()]

    recs = []
    weak = sorted([m for m in masteries if m.status == "Weak"], key=lambda x: x.accuracy)
    improved = [
        m for m in masteries
        if m.previous_score is not None and m.last_score > m.previous_score
    ]
    for w in weak[:2]:
        recs.append(f"Revise {w.topic_name} in {w.subject_name} ({w.accuracy:.0f}% accuracy) with a {w.recommended_difficulty} revision quiz.")
    for imp in improved[:2]:
        delta = imp.last_score - imp.previous_score
        recs.append(f"Your {imp.subject_name} ({imp.topic_name}) performance improved by +{delta:.0f}% on your latest attempt.")
    if not recs and marks:
        weak_marks = [m for m in marks if m.category == "Weak"]
        if weak_marks:
            recs.append(f"Practice {weak_marks[0].topic_name} ({weak_marks[0].percentage:.0f}%) to move it above 70%.")
    if not recs:
        recs.append("Your recent topic accuracy is solid! Try a Hard-difficulty mixed quiz to lock in mastery.")
    return recs


def generate_ai_study_plan_items(
    topics,
    topic_scores,
    subject_scores,
    available_hours,
    exam_date=None,
    period="Weekly",
):
    if not topics:
        return []

    today = date.today()
    days_window = 1 if period == "Daily" else (7 if period == "Weekly" else 30)
    if exam_date and exam_date > today:
        days_window = min(days_window, max(1, (exam_date - today).days))

    max_sessions = min(len(topics), max(3, int(days_window * max(1, round(available_hours / 1.5)))))
    max_sessions = min(max_sessions, 21)

    ordered = sorted(
        topics,
        key=lambda t: (
            topic_scores.get((t.subject_id, t.title.strip().lower()), subject_scores.get(t.subject_id, 50)),
            t.deadline or exam_date or date.max,
            t.revision_count,
        ),
    )[:max_sessions]

    sessions = []
    per_day = max(1, round(available_hours / 1.5))
    for idx, topic in enumerate(ordered):
        day_offset = (idx // per_day) % days_window
        scheduled = today + timedelta(days=day_offset)
        score = topic_scores.get((topic.subject_id, topic.title.strip().lower()), subject_scores.get(topic.subject_id, 50))
        is_urgent = (topic.deadline and topic.deadline <= today + timedelta(days=7)) or (exam_date and exam_date <= today + timedelta(days=10))
        priority = "High" if score <= 50 or is_urgent else ("Medium" if score <= 75 else "Low")
        duration = round(min(2.5, max(0.5, available_hours / per_day)), 1)
        sessions.append({
            "topic": topic,
            "scheduled_date": scheduled,
            "hour": 17 + (idx % per_day),
            "duration_hours": duration,
            "priority": priority,
            "plan_type": period if period in ("Daily", "Weekly", "Monthly") else "Weekly",
        })
    return sessions


def _call_gemini_chat(system_instruction, history_messages, user_message, timeout=20):
    api_key = _gemini_key()
    if not api_key:
        return None
    contents = []
    for item in (history_messages or [])[-8:]:
        role = "model" if item.get("role") == "assistant" else "user"
        text = str(item.get("content") or "").strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": user_message}]})
    payload = json.dumps({
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.65, "maxOutputTokens": 700},
    }).encode("utf-8")
    ctx = _ssl_context()
    headers = _gemini_headers(api_key)
    for model in _candidate_models():
        url = _gemini_endpoint(model)
        req = urllib.request.Request(url, data=payload, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            if text:
                return text
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")[:200]
            print(f"[Depali Gemini Error] model={model} status={exc.code} body={body}", flush=True)
            if exc.code in (404, 429, 500, 503):
                continue
            return None
        except (TimeoutError, OSError, urllib.error.URLError) as exc:
            print(f"[Depali Gemini Timeout/Network] model={model} err={exc}", flush=True)
            continue
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            print(f"[Depali Gemini Error] model={model} err={exc}", flush=True)
            return None
    return None


AI_ASSISTANTS = [
    {
        "key": "rushda",
        "name": "Rushda",
        "title": "Rushda AI Assistant",
        "role": "Calm Exam Strategist & Study Coach",
        "tagline": "Structured revision plans, calm exam guidance & clear explanations",
        "avatar": "/static/images/assistants/rushda.png",
        "accent": "#7c3aed",
        "persona": "calm, well-organized, reassuring female exam strategist and study coach",
    },
    {
        "key": "priyanka",
        "name": "Priyanka",
        "title": "Priyanka AI Assistant",
        "role": "Smart Learning & Career Mentor",
        "tagline": "Smart study tips, exam preparation & career roadmap support",
        "avatar": "/static/images/assistants/priyanka.png",
        "accent": "#ec4899",
        "persona": "warm, motivating, insightful female smart-learning and career mentor",
    },
    {
        "key": "deepika",
        "name": "Deepika",
        "title": "Deepika AI Assistant",
        "role": "Doubt Solver & Quick Revision Guide",
        "tagline": "Friendly doubt solving, step-by-step examples & memory tricks",
        "avatar": "/static/images/assistants/deepika.png",
        "accent": "#6366f1",
        "persona": "friendly, approachable, sharp female doubt solver who breaks down tough topics simply",
    },
    {
        "key": "depali",
        "name": "Deepali",
        "title": "Deepali AI Assistant",
        "role": "Concept Clarity & Daily Study Partner",
        "tagline": "Your all-round Gemini mentor for syllabus, quizzes & daily goals",
        "avatar": "/static/images/assistants/depali.png",
        "accent": "#8b5cf6",
        "persona": "warm, encouraging, intelligent female daily study partner and concept guide",
    },
]

_ASSISTANT_MAP = {item["key"]: item for item in AI_ASSISTANTS}


def get_assistant_profile(key=None):
    clean = str(key or "depali").strip().lower()
    return _ASSISTANT_MAP.get(clean, _ASSISTANT_MAP["depali"])


def ask_depali_assistant(user_message, student_context, history=None, assistant_key="depali"):
    """StudySphere AI Assistant (Rushda, Priyanka, Deepika, Deepali) powered by Google Gemini."""
    mentor = get_assistant_profile(assistant_key)
    m_name = mentor["name"]
    m_title = mentor["title"]

    question = (user_message or "").strip()
    if not question:
        return f"Hi! Main {m_name} hoon, aapki AI study assistant. Aaj kis subject ya topic me help chahiye?", f"{m_name} AI"

    name = student_context.get("name", "Student")
    course = student_context.get("course", "")
    semester = student_context.get("semester", "")
    subjects = student_context.get("subjects", [])
    weak_topics = student_context.get("weak_topics", [])
    pending_topics = student_context.get("pending_topics", [])
    avg_score = student_context.get("avg_score", 0)
    study_goal = student_context.get("study_goal", 3.0)

    context_block = (
        f"Student Name: {name}\n"
        f"Course/Semester: {course} ({semester})\n"
        f"Daily Study Goal: {study_goal} hrs/day\n"
        f"Average Quiz/Marks Score: {avg_score}%\n"
        f"Subjects: {', '.join(subjects[:12]) or 'None added yet'}\n"
        f"Weak Topics (priority): {', '.join(weak_topics[:8]) or 'None detected yet'}\n"
        f"Pending Syllabus Topics: {', '.join(pending_topics[:10]) or 'All caught up'}\n"
    )
    system_instruction = (
        f"You are {m_name}, a {mentor['persona']} built inside StudySphere and powered by Google Gemini. "
        f"Always identify yourself as {m_title} when greeted or asked. "
        "Reply in the same language the student uses (English, Hindi, or Hinglish). "
        "Give clear, practical, structured explanations, memory tricks, exam tips, and personalized guidance "
        "grounded in the student's live StudySphere context below. Keep responses concise (under 220 words unless asked for detail).\n\n"
        f"LIVE STUDENT CONTEXT:\n{context_block}"
    )

    ai_reply = _call_gemini_chat(system_instruction, history, question, timeout=20)
    if ai_reply:
        return ai_reply, f"{m_name} AI · Gemini"

    # Smart context-aware fallback when GEMINI_API_KEY is not configured
    q_low = question.lower()
    if any(w in q_low for w in ("hi", "hello", "hey", "namaste", "who are you", "kaun ho")):
        weak_hint = f" Abhi aapke weak topics me {weak_topics[0]} top priority par hai." if weak_topics else ""
        return (
            f"Hi {name}! Main **{m_name}**, aapki StudySphere AI Assistant hoon.{weak_hint} "
            "Aap mujhse kisi bhi concept ka simple explanation, exam revision plan, ya weak topics par strategy pooch sakte ho."
        ), f"{m_name} AI · Smart Mode"

    if any(w in q_low for w in ("weak", "kamzor", "improve", "score", "marks")):
        if weak_topics:
            bullets = "\n".join(f"- {item}" for item in weak_topics[:4])
            return (
                f"{name}, aapke recent quizzes aur marks ke hisaab se in topics par sabse pehle focus karein:\n{bullets}\n\n"
                "Tip: Har weak topic par 10-question Medium quiz attempt karein aur galat answers ke explanations notes me save karein."
            ), f"{m_name} AI · Smart Mode"
        return (
            f"{name}, abhi koi weak topic detect nahi hua hai (Average: {avg_score}%). "
            "Syllabus page se kisi bhi topic par click karke AI Quiz dein, main turant aapke weak areas identify kar dungi."
        ), f"{m_name} AI · Smart Mode"

    if any(w in q_low for w in ("plan", "schedule", "timetable", "study next", "kya padhu", "today")):
        focus_items = weak_topics[:2] + [t for t in pending_topics if t not in weak_topics][:2]
        if focus_items:
            steps = "\n".join(f"{idx}. **{item}** — 45 min focused revision + 10 min quick quiz" for idx, item in enumerate(focus_items, 1))
            return (
                f"Aaj ke {study_goal}h target ke liye mera suggested mini-plan:\n{steps}\n\n"
                "Full Daily/Weekly/Monthly timetable ke liye Study Planner me **Auto-Generate Plan** use karein."
            ), f"{m_name} AI · Smart Mode"
        return (
            f"Aapka daily target {study_goal} hours hai. Pehle Syllabus me apne subjects/topics import karein, "
            "phir main aapke weak topics ke hisaab se exact slot-by-slot plan bana dungi."
        ), f"{m_name} AI · Smart Mode"

    if any(w in q_low for w in ("syllabus", "pending", "remaining", "topic")):
        if pending_topics:
            items = "\n".join(f"- {t}" for t in pending_topics[:5])
            return (
                f"Aapke remaining syllabus topics:\n{items}\n\n"
                "Kisi bhi topic par click karke turant topic-wise AI Quiz start kar sakte hain."
            ), f"{m_name} AI · Smart Mode"
        return "Aapke syllabus me abhi koi pending topic nahi hai! Naya syllabus upload/paste karne ke liye Syllabus Tracker kholein.", f"{m_name} AI · Smart Mode"

    return (
        f"Main **{m_title}** hoon — maine aapka sawal note kar liya: *\"{question[:120]}\"*.\n\n"
        f"- **Quick Strategy:** Is topic ko 3 steps me padhein: (1) Core definition & diagram, (2) 2 solved examples, (3) 5-question AI Quiz.\n"
        f"- **Your Current Focus:** {', '.join((weak_topics or pending_topics)[:3]) or 'Add a subject in Syllabus to personalize further'}.\n\n"
        "Live Google Gemini answers ke liye environment me `GEMINI_API_KEY` set kar dein."
    ), f"{m_name} AI · Smart Mode"


def extract_document_text(file_storage):
    """Extract clean text from uploaded PDF, TXT, or MD notes/PYQ files."""
    if not file_storage or not getattr(file_storage, "filename", ""):
        return "", ""
    filename = str(file_storage.filename).strip()[:160]
    lower = filename.lower()
    raw_bytes = file_storage.read(6_000_000)  # 6 MB cap
    if not raw_bytes:
        return "", filename

    if lower.endswith(".pdf") or raw_bytes.startswith(b"%PDF"):
        # Primary: pypdf if installed
        try:
            from io import BytesIO
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(raw_bytes))
            parts = []
            for page in reader.pages[:40]:
                txt = (page.extract_text() or "").strip()
                if txt:
                    parts.append(txt)
            extracted = "\n\n".join(parts).strip()
            if extracted:
                return extracted[:20000], filename
        except Exception:
            pass
        # Pure-Python fallback for simple uncompressed text PDFs
        chunks = re.findall(rb"\(([^()]{3,200})\)\s*Tj", raw_bytes)
        if chunks:
            decoded = " ".join(c.decode("latin-1", errors="ignore") for c in chunks)
            decoded = re.sub(r"\s+", " ", decoded).strip()
            if len(decoded) >= 30:
                return decoded[:20000], filename
        return "", filename

    # Plain text / markdown / csv
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1", errors="ignore")
    return text.strip()[:20000], filename


def _fallback_exam_pack(title, raw_text, doc_type, subject_name, mentor):
    lines = [
        re.sub(r"^(?:[-*•]+|\d+[.)])\s*", "", ln).strip()
        for ln in (raw_text or "").splitlines()
        if len(ln.strip()) >= 8
    ]
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+|\n+", raw_text or "")
        if len(s.strip()) >= 18
    ]
    key_points = []
    for item in (lines + sentences):
        clean = item[:180]
        if clean and clean not in key_points:
            key_points.append(clean)
        if len(key_points) >= 7:
            break
    if not key_points:
        key_points = [
            f"Core fundamentals and definitions of {title}.",
            f"Key formulas, diagrams, and step-by-step derivations in {subject_name or title}.",
            "Common exam edge cases and frequent mistakes to avoid.",
        ]

    expected_questions = []
    for idx, pt in enumerate(key_points[:6], start=1):
        marks = "10M" if idx <= 2 else "5M"
        snippet = pt.rstrip(".?!")
        expected_questions.append({
            "q": f"Explain in detail: {snippet}?" if doc_type != "PYQ" else f"[High-Yield PYQ #{idx}] Discuss {snippet} with an example.",
            "marks": marks,
            "answer": f"Define the core concept clearly, write the standard rule/formula, and illustrate '{snippet[:90]}' with a neat diagram or solved example.",
        })

    mcqs = []
    for idx, pt in enumerate(key_points[:5], start=1):
        short_pt = pt[:110].rstrip(".")
        mcqs.append({
            "id": idx,
            "question": f"Which statement accurately reflects this key concept from '{title}'?",
            "options": [
                short_pt,
                f"It is completely unrelated to {subject_name or title}.",
                "It only applies when all constraints are ignored.",
                "None of the core principles apply in exam problems.",
            ],
            "correct_index": 0,
            "explanation": f"Directly covered in your uploaded {doc_type.lower()}: {short_pt}.",
        })

    tip = (
        f"{mentor['name']}'s Exam Tip: Pehle 1-Page Cheat Sheet 2 baar revise karo, "
        f"phir 10M expected questions ke key points likh kar practice karo."
    )
    return {
        "cheat_sheet": key_points,
        "expected_questions": expected_questions,
        "mcqs": mcqs,
        "study_tip": tip,
    }, f"{mentor['name']} AI · Smart Analyzer"


def generate_exam_pack(title, raw_text, doc_type="Notes", subject_name="", assistant_key="depali"):
    """Generate 1-Page Cheat Sheet, Expected Exam Questions, and 5 Practice MCQs from notes/PYQ."""
    mentor = get_assistant_profile(assistant_key)
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return _fallback_exam_pack(title, "", doc_type, subject_name, mentor)

    prompt = (
        f"You are {mentor['name']}, a {mentor['persona']} inside StudySphere.\n"
        f"Analyze the following university {doc_type} titled '{title}' "
        f"{f'for subject {subject_name}' if subject_name else ''}.\n"
        "Return ONLY a JSON object with exact keys:\n"
        '- "cheat_sheet": array of 6 to 8 concise, high-yield bullet strings (formulas, definitions, key rules)\n'
        '- "expected_questions": array of 6 objects with keys "q" (exam question string), "marks" ("5M" or "10M"), "answer" (concise 2-3 sentence model answer)\n'
        '- "mcqs": array of 5 objects with keys "question" (string), "options" (array of 4 strings), "correct_index" (0-3), "explanation" (1 sentence)\n'
        '- "study_tip": 1 concise personalized exam tip string (under 30 words)\n\n'
        f"SOURCE CONTENT:\n{cleaned[:10000]}"
    )

    ai_data = _call_gemini_json(prompt, timeout=24)
    if isinstance(ai_data, dict):
        cheat_sheet = [str(x).strip()[:240] for x in (ai_data.get("cheat_sheet") or []) if str(x).strip()][:10]
        raw_eqs = ai_data.get("expected_questions") or []
        expected_questions = []
        for item in raw_eqs[:10]:
            if isinstance(item, dict) and str(item.get("q") or "").strip():
                expected_questions.append({
                    "q": str(item.get("q")).strip()[:260],
                    "marks": str(item.get("marks") or "5M").strip()[:10],
                    "answer": str(item.get("answer") or "Review key steps and examples.").strip()[:500],
                })
        raw_mcqs = ai_data.get("mcqs") or []
        mcqs = []
        for idx, item in enumerate(raw_mcqs[:5], start=1):
            if not isinstance(item, dict):
                continue
            opts = item.get("options") or []
            try:
                c_idx = int(item.get("correct_index"))
            except (TypeError, ValueError):
                continue
            q_txt = str(item.get("question") or "").strip()
            if q_txt and len(opts) == 4 and 0 <= c_idx <= 3:
                mcqs.append({
                    "id": idx,
                    "question": q_txt[:260],
                    "options": [str(o).strip()[:160] for o in opts],
                    "correct_index": c_idx,
                    "explanation": str(item.get("explanation") or "Review this concept in your cheat sheet.").strip()[:260],
                })
        study_tip = str(ai_data.get("study_tip") or "").strip()[:240]
        if cheat_sheet and expected_questions and mcqs:
            return {
                "cheat_sheet": cheat_sheet,
                "expected_questions": expected_questions,
                "mcqs": mcqs,
                "study_tip": study_tip or f"{mentor['name']}'s Tip: Revise the cheat sheet and attempt all 5 MCQs before exams.",
            }, f"{mentor['name']} AI · Gemini"

    return _fallback_exam_pack(title, cleaned, doc_type, subject_name, mentor)


def _fallback_flashcards(deck_name, raw_text, subject_name, count):
    lines = [
        re.sub(r"^(?:[-*•]+|\d+[.)])\s*", "", ln).strip()
        for ln in (raw_text or "").splitlines()
        if len(ln.strip()) >= 8
    ]
    cards = []
    for ln in lines:
        if ":" in ln and len(ln.split(":", 1)[0]) <= 80:
            term, definition = ln.split(":", 1)
            if term.strip() and definition.strip():
                cards.append({
                    "front": f"What is {term.strip()}?",
                    "back": definition.strip()[:350],
                    "hint": f"Key concept in {subject_name or deck_name}",
                })
        elif len(ln) >= 18:
            words = ln.split()
            key_phrase = " ".join(words[:4]).rstrip(".,;:")
            cards.append({
                "front": f"Explain: {key_phrase} ({deck_name})",
                "back": ln[:350],
                "hint": f"Recall the core rule in {deck_name}",
            })
        if len(cards) >= count:
            break

    templates = [
        (f"Define the core principle of {deck_name}.", f"{deck_name} focuses on structured rules, key definitions, and practical application in {subject_name or 'this subject'}.", "Start with the formal definition"),
        (f"What is the most common exam mistake in {deck_name}?", f"Skipping boundary conditions, formulas, or step-by-step justification while solving {deck_name} problems.", "Think about edge cases"),
        (f"Give one real-world use case of {deck_name}.", f"{deck_name} is applied to optimize reliability, accuracy, and efficiency in real-world {subject_name or 'engineering'} systems.", "Connect theory to practice"),
        (f"How do you quickly revise {deck_name} before an exam?", f"Summarize key formulas, draw one labeled diagram, and solve 2 high-yield previous year questions on {deck_name}.", "3-step revision rule"),
        (f"What key terms should every answer on {deck_name} include?", f"Core definition, governing rule/theorem, complexity or trade-off, and a neat illustrative example.", "Examiner marking rubric"),
        (f"Compare basic vs. advanced problems in {deck_name}.", f"Basic problems test direct formula/definition recall; advanced problems combine multiple constraints and edge cases.", "Look for multi-step constraints"),
    ]
    idx = 0
    while len(cards) < count and idx < len(templates):
        f_txt, b_txt, h_txt = templates[idx]
        cards.append({"front": f_txt, "back": b_txt, "hint": h_txt})
        idx += 1
    return cards[:count], "Smart Card Builder"


def generate_flashcards(deck_name, raw_text="", subject_name="", count=6, assistant_key="depali"):
    """Generate crisp spaced-repetition flashcards via Gemini AI with smart offline fallback."""
    mentor = get_assistant_profile(assistant_key)
    count = max(4, min(10, int(count or 6)))
    title = (deck_name or subject_name or "Study Deck").strip()[:120]
    cleaned = (raw_text or "").strip()

    source_block = f"\nSource notes:\n{cleaned[:7000]}" if cleaned else ""
    prompt = (
        f"You are {mentor['name']}, a {mentor['persona']} inside StudySphere.\n"
        f"Create exactly {count} high-yield exam revision flashcards for '{title}'"
        f"{f' (Subject: {subject_name})' if subject_name else ''}.{source_block}\n"
        "Return ONLY a JSON array of objects, each with keys:\n"
        '- "front": concise question or term prompt (under 140 chars)\n'
        '- "back": crisp, memorable answer (1-3 sentences, under 320 chars)\n'
        '- "hint": short 4-8 word memory cue (under 90 chars)\n'
    )
    ai_items = _call_gemini_json(prompt, timeout=20)
    if isinstance(ai_items, list) and ai_items:
        cards = []
        for item in ai_items[:count]:
            if not isinstance(item, dict):
                continue
            front = str(item.get("front") or "").strip()[:240]
            back = str(item.get("back") or "").strip()[:500]
            hint = str(item.get("hint") or "").strip()[:180]
            if front and back:
                cards.append({"front": front, "back": back, "hint": hint})
        if len(cards) >= 3:
            return cards, f"{mentor['name']} AI · Gemini"

    return _fallback_flashcards(title, cleaned, subject_name, count)


def _call_gemini_vision_json(prompt, image_b64="", mime_type="image/jpeg", timeout=26):
    api_key = _gemini_key()
    if not api_key:
        return None
    parts = [{"text": prompt}]
    if image_b64:
        parts.append({
            "inlineData": {
                "mimeType": mime_type or "image/jpeg",
                "data": image_b64,
            }
        })
    payload = json.dumps({
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.35},
    }).encode("utf-8")
    ctx = _ssl_context()
    headers = _gemini_headers(api_key)
    for model in _candidate_models():
        url = _gemini_endpoint(model)
        req = urllib.request.Request(url, data=payload, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")[:200]
            print(f"[Gemini Vision Error] model={model} status={exc.code} body={body}", flush=True)
            if exc.code in (404, 429, 500, 503):
                continue
            return None
        except (TimeoutError, OSError, urllib.error.URLError) as exc:
            print(f"[Gemini Vision Timeout/Network] model={model} err={exc}", flush=True)
            continue
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            print(f"[Gemini Vision Error] model={model} err={exc}", flush=True)
            return None
    return None


def solve_doubt_snap(image_b64="", mime_type="image/jpeg", question_note="", subject_name="", assistant_key="depali"):
    """Solve a photo or typed student doubt step-by-step via Google Gemini Vision with smart fallback."""
    mentor = get_assistant_profile(assistant_key)
    note = (question_note or "").strip()
    sub = (subject_name or "").strip()

    prompt = (
        f"You are {mentor['name']}, a {mentor['persona']} inside StudySphere.\n"
        f"Carefully read the student's uploaded question photo{' and note: ' + note if note else ''}"
        f"{f' (Subject: {sub})' if sub else ''}.\n"
        "Solve it clearly, accurately, and step-by-step for an Indian college/school exam student.\n"
        "Return ONLY a JSON object with exact keys:\n"
        '- "title": concise 4-10 word title of the question (string)\n'
        '- "detected_topic": short topic name (string)\n'
        '- "steps": array of 3 to 6 clear, numbered-ready step strings explaining each step cleanly\n'
        '- "final_answer": crisp final answer or conclusion (string)\n'
        '- "concept_trick": 1 memorable exam shortcut, formula, or mistake-to-avoid tip (string)\n'
    )
    ai_data = _call_gemini_vision_json(prompt, image_b64=image_b64, mime_type=mime_type, timeout=26)
    if isinstance(ai_data, dict):
        steps = [str(s).strip()[:420] for s in (ai_data.get("steps") or []) if str(s).strip()][:8]
        final_ans = str(ai_data.get("final_answer") or "").strip()[:500]
        if steps and final_ans:
            return {
                "title": str(ai_data.get("title") or note[:90] or "Solved Photo Doubt").strip()[:160],
                "detected_topic": str(ai_data.get("detected_topic") or sub or "Core Concept").strip()[:120],
                "steps": steps,
                "final_answer": final_ans,
                "concept_trick": str(ai_data.get("concept_trick") or f"{mentor['name']}'s Tip: Double-check units and boundary conditions.").strip()[:360],
            }, f"{mentor['name']} Vision · Gemini"

    label = note[:110] if note else (f"{sub} Question Snap" if sub else "Uploaded Question Snap")
    return {
        "title": label[:160],
        "detected_topic": sub or "Problem Solving",
        "steps": [
            f"Identify all given values, constraints, and what needs to be proved/calculated in '{label[:70]}'.",
            f"Write down the governing formula, theorem, or algorithm from {sub or 'your chapter notes'}.",
            "Substitute values carefully step-by-step, keeping units and signs consistent at each line.",
            "Verify edge cases and box your final simplified result clearly for full exam marks.",
        ],
        "final_answer": (
            f"Structured 4-step solution framework ready for '{label[:80]}'. "
            "Set GEMINI_API_KEY in .env for live photo OCR & exact numerical/code solving."
        ),
        "concept_trick": (
            f"{mentor['name']}'s Exam Trick: Writing the given data + formula first secures step-marking "
            "even on tough 10-mark questions."
        ),
    }, f"{mentor['name']} AI · Smart Mode"

