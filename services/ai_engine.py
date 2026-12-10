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
    return os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip() or "gemini-2.0-flash"


def _call_gemini_json(prompt, timeout=18):
    api_key = _gemini_key()
    if not api_key:
        return None
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{_gemini_model()}:generateContent?key={api_key}"
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except (urllib.error.URLError, KeyError, ValueError, TypeError, json.JSONDecodeError):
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
