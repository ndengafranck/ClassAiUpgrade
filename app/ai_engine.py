"""
Q&A engine for a classroom.

Primary path: Groq's free API (https://console.groq.com/keys) running an
open-weight model (Llama 3.3). Groq has a genuinely free tier, no credit
card required, which is why it's the default here instead of paid APIs.

If no GROQ_API_KEY is configured, the app falls back to the original
keyword-matching logic so the app still works out of the box.
"""
import os
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from . import models

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

_client = None
if GROQ_API_KEY:
    try:
        from groq import Groq
        _client = Groq(api_key=GROQ_API_KEY)
    except Exception:
        _client = None


def _build_context(classroom: models.ClassRoom) -> str:
    """Turns the classroom's structured data into plain text context for the model."""
    lines = [f"Class name: {classroom.name}"]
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
        "You are the information assistant for a single university/school class. "
        "Answer ONLY using the class information provided below. "
        "If the answer isn't in the provided information, say you don't have "
        "that information and suggest the student contact the instructor or HOD. "
        "Keep answers short and direct (1-4 sentences), friendly, and specific to this class. "
        "Do not make up dates, names, or links that are not in the context.\n\n"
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

    return "I'm not sure about that. Try asking about the schedule, assignments, materials, important dates, or office hours — or contact your instructor directly."


def answer_query(db: Session, classroom: models.ClassRoom, question: str, history: list) -> str:
    if _client is not None:
        try:
            return _ai_answer(classroom, question, history)
        except Exception:
            # Network/API hiccup -> fall back gracefully instead of crashing the chat
            return _keyword_answer(classroom, question)
    return _keyword_answer(classroom, question)
