"""
Q&A engine for a classroom.

Primary path: Groq's free API (https://console.groq.com/keys) running an
open-weight model (Llama 3.3). Groq has a genuinely free tier, no credit
card required, which is why it's the default here instead of paid APIs.

If no GROQ_API_KEY is configured, the app falls back to the original
keyword-matching logic so the app still works out of the box.
"""
import os
import logging
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from . import models

load_dotenv()

logger = logging.getLogger("classai.ai_engine")
logging.basicConfig(level=logging.INFO)

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

_client = None
_init_error = None

if not GROQ_API_KEY:
    logger.warning("GROQ_API_KEY is not set — running in keyword-fallback mode.")
else:
    try:
        from groq import Groq
        _client = Groq(api_key=GROQ_API_KEY)
        logger.info("Groq client initialized OK (model=%s).", GROQ_MODEL)
    except Exception as e:
        _init_error = str(e)
        _client = None
        logger.error("Failed to initialize Groq client: %s", e)


def _build_context(classroom: models.ClassRoom) -> str:
    """Turns the classroom's structured data into plain text context for the model."""
    lines = [f"Class name: {classroom.name}"]
    if classroom.instructor and classroom.instructor.name:
        lines.append(f"Instructor (created this class): {classroom.instructor.name}")
    if classroom.hod_name:
        lines.append(f"Head of Department: {classroom.hod_name}")
    if classroom.delegate_name:
        lines.append(f"Class delegate: {classroom.delegate_name}")
    if classroom.schedule:
        lines.append(f"Schedule: {classroom.schedule}")
    if classroom.location:
        lines.append(f"Location: {classroom.location}")
    if classroom.syllabus_link:
        lines.append(f"Syllabus link: {classroom.syllabus_link}")
    if classroom.office_hours:
        lines.append(f"Office hours: {classroom.office_hours}")
    if classroom.contact_email:
        lines.append(f"Contact email: {classroom.contact_email}")
    if classroom.required_materials:
        lines.append("Required materials:\n" + classroom.required_materials)

    if classroom.assignments:
        lines.append("Assignments:")
        for a in sorted(classroom.assignments, key=lambda x: x.due_date or __import__("datetime").date.max):
            due = a.due_date.isoformat() if a.due_date else "no date set"
            lines.append(f" - {a.name} (due {due})")

    if classroom.important_dates:
        lines.append("Important dates:")
        for d in sorted(classroom.important_dates, key=lambda x: x.date or __import__("datetime").date.max):
            due = d.date.isoformat() if d.date else "no date set"
            lines.append(f" - {d.description}: {due}")

    return "\n".join(lines)


def _ai_answer(classroom: models.ClassRoom, question: str, history: list) -> str:
    context = _build_context(classroom)

    system_prompt = (
        "You are the assistant for a single university/school class, and you handle two "
        "different kinds of questions differently:\n\n"
        "1. CLASS LOGISTICS questions (instructor/HOD/delegate name, schedule, location, "
        "office hours, syllabus link, contact email, required materials, assignment due dates, "
        "important dates like exams/midterms) — answer ONLY using the class information given "
        "below. Never guess or invent a name, date, or link. If the specific fact isn't in the "
        "information provided, say you don't have that information and suggest the student "
        "contact the instructor or HOD.\n\n"
        "2. LEARNING HELP questions (explaining a concept, helping think through an assignment, "
        "study tips, 'how should I approach this') — you may use your general knowledge to "
        "actually help, the same way a helpful tutor would. Use the class information below for "
        "context (e.g. what materials/topics the class covers) where relevant, but you are not "
        "restricted to only that text for these questions. For homework help, guide the student's "
        "thinking rather than just handing over a finished answer, unless they clearly just need "
        "a quick factual check.\n\n"
        "Keep answers concise and friendly, and make clear which mode you're answering in only "
        "if it's ambiguous which one the student meant.\n\n"
        f"--- CLASS INFORMATION ---\n{context}\n--- END CLASS INFORMATION ---"
    )

    messages = [{"role": "system", "content": system_prompt}]
    for h in history[-6:]:  # last few turns for follow-up questions
        messages.append({"role": h.role, "content": h.content})
    messages.append({"role": "user", "content": question})

    completion = _client.chat.completions.create(
        model=GROQ_MODEL,
        messages=messages,
        temperature=0.3,
        max_tokens=300,
    )
    return completion.choices[0].message.content.strip()


def _keyword_answer(classroom: models.ClassRoom, question: str) -> str:
    """Original rule-based fallback, fixed and grounded on live DB data."""
    q = question.lower().strip()

    if "instructor" in q or "who created" in q or "who made" in q or "who owns" in q:
        instructor_name = classroom.instructor.name if classroom.instructor else "not set"
        return f"This class was created by {instructor_name}, the instructor for {classroom.name}."
    if "hod" in q or "head of department" in q:
        return f"The Head of Department for {classroom.name} is {classroom.hod_name or 'not set'}."
    if "delegate" in q:
        return f"The class delegate is {classroom.delegate_name or 'not set'}."
    if any(k in q for k in ("schedule", "when", "time", "day")):
        return f"{classroom.name} meets {classroom.schedule or 'schedule not set'} at {classroom.location or 'location not set'}."
    if any(k in q for k in ("location", "where", "room")):
        return f"The class is held at: {classroom.location or 'not set'}."
    if "syllabus" in q:
        return f"You can find the syllabus here: {classroom.syllabus_link or 'not set'}."
    if "office hours" in q or "help" in q:
        return f"Instructor office hours are: {classroom.office_hours or 'not set'}."
    if any(k in q for k in ("material", "book", "textbook", "software")):
        return classroom.required_materials or "No specific required materials listed."
    if any(k in q for k in ("assignment", "homework", "due")):
        if not classroom.assignments:
            return "No assignments listed."
        upcoming = sorted(classroom.assignments, key=lambda a: a.due_date or __import__("datetime").date.max)[:3]
        return "Upcoming assignments:\n" + "\n".join(
            f" - {a.name} (due {a.due_date.isoformat() if a.due_date else 'TBD'})" for a in upcoming
        )
    if any(k in q for k in ("date", "midterm", "final", "exam")):
        if not classroom.important_dates:
            return "No important dates listed yet."
        return "Important dates:\n" + "\n".join(
            f" - {d.description}: {d.date.isoformat() if d.date else 'TBD'}" for d in classroom.important_dates
        )
    if "contact" in q or "email" in q:
        return f"Contact email: {classroom.contact_email or 'not listed, check the syllabus.'}"
    if "thank" in q:
        return "You're welcome!"
    if "hello" in q or "hi" == q:
        return f"Hello! I can answer questions about {classroom.name} — try asking about the schedule, assignments, or office hours."

    return (
        "I can only answer questions about class logistics right now (instructor, schedule, "
        "assignments, materials, important dates, office hours) — I don't have an AI connected "
        "for open-ended help like explaining concepts or working through assignments. "
        "Ask your instructor to add a GROQ_API_KEY to enable that."
    )


def answer_query(db: Session, classroom: models.ClassRoom, question: str, history: list) -> str:
    if _client is not None:
        try:
            return _ai_answer(classroom, question, history)
        except Exception as e:
            # Network/API hiccup -> fall back gracefully instead of crashing the chat,
            # but log it so it's actually diagnosable instead of a silent swallow.
            logger.error("Groq API call failed: %s", e)
            return "[AI unavailable, offline mode] " + _keyword_answer(classroom, question)
    return "[AI not connected, offline mode] " + _keyword_answer(classroom, question)
