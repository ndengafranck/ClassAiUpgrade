"""
Q&A engine for a classroom.

Primary path: Groq's free API (https://console.groq.com/keys) running an
open-weight model (Llama 3.3). Groq has a genuinely free tier, no credit
card required, which is why it's the default here instead of paid APIs.

If no GROQ_API_KEY is configured, the app falls back to the original
keyword-matching logic so the app still works out of the box.
"""
import os
import json
import re
import logging
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from . import models, web_search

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
    lines = [f"Class name: {classroom.display_name}"]
    if classroom.course and classroom.course.description:
        lines.append(f"Course description: {classroom.course.description}")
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


SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search_web",
        "description": (
            "Search the public internet. Use this when a student asks you to find "
            "something you don't already know from the class information — e.g. "
            "a textbook or PDF, a tutorial, documentation, or any other external "
            "resource. Do not use it for class logistics questions (schedule, "
            "instructor, assignments) — those come only from the class information."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query, e.g. 'Introduction to Algorithms CLRS 4th edition pdf'",
                }
            },
            "required": ["query"],
        },
    },
}


def _ai_answer(classroom: models.ClassRoom, question: str, history: list) -> str:
    context = _build_context(classroom)

    system_prompt = (
        "You are the assistant for a single university/school class, and you handle three "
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
        "3. FIND-SOMETHING-ONLINE questions (find a book, a PDF, a tutorial, a link to download "
        "something, 'search for...') — use the search_web tool to find real results, then present "
        "the actual titles and URLs you got back. Never invent a URL. If search comes back empty "
        "or isn't available, say so honestly instead of making something up.\n\n"
        "Keep answers concise and friendly, and make clear which mode you're answering in only "
        "if it's ambiguous which one the student meant.\n\n"
        f"--- CLASS INFORMATION ---\n{context}\n--- END CLASS INFORMATION ---"
    )

    messages = [{"role": "system", "content": system_prompt}]
    for h in history[-6:]:  # last few turns for follow-up questions
        messages.append({"role": h.role, "content": h.content})
    messages.append({"role": "user", "content": question})

    tools = [SEARCH_TOOL] if web_search.is_available() else None

    try:
        completion = _client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.3,
            max_tokens=500,
            tools=tools,
            tool_choice="auto" if tools else None,
        )
    except Exception as e:
        # Groq/Llama sometimes emits the tool call as plain text
        # (`<function=search_web{"query": "..."}></function>`) instead of a
        # proper structured call, which Groq's own parser then rejects with
        # a 400 "tool_use_failed". Recover by pulling the query straight out
        # of the error, running the search ourselves, and asking again
        # without tools so it can't fail the same way twice.
        if "tool_use_failed" in str(e) and tools:
            logger.warning("Groq tool_use_failed, recovering manually: %s", e)
            match = re.search(r'search_web\{"query":\s*"([^"]+)"', str(e))
            query = match.group(1) if match else question
            results = web_search.search_web(query)
            messages.append({
                "role": "system",
                "content": (
                    "Web search results for '" + query + "':\n"
                    + (json.dumps(results) if results else "No results found.")
                ),
            })
            retry = _client.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
                temperature=0.3,
                max_tokens=500,
            )
            return retry.choices[0].message.content.strip()
        raise

    reply = completion.choices[0].message

    # If the model wants to search, run the search(es), feed results back, and
    # ask it to produce the final answer. Cap at one round-trip so a flaky model
    # can't loop forever calling tools.
    if reply.tool_calls:
        messages.append({
            "role": "assistant",
            "content": reply.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in reply.tool_calls
            ],
        })
        for tc in reply.tool_calls:
            if tc.function.name == "search_web":
                try:
                    args = json.loads(tc.function.arguments)
                    query = args.get("query", question)
                except (json.JSONDecodeError, TypeError):
                    query = question
                results = web_search.search_web(query)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(results) if results else "No results found.",
                })

        final = _client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.3,
            max_tokens=500,
        )
        return final.choices[0].message.content.strip()

    return reply.content.strip()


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


def draft_course(description: str) -> dict:
    """
    Turns an instructor's rough spoken/typed description of a course into
    structured fields (title, code, description) they can review and edit
    before saving. Returns {} if the AI isn't available or the call fails --
    callers should fall back to letting the instructor fill the form by hand.
    """
    if _client is None:
        return {}

    system_prompt = (
        "You turn an instructor's rough description of a course they teach into "
        "structured fields. Respond with ONLY a JSON object, no markdown formatting, "
        "no explanation, in exactly this shape: "
        '{"title": "...", "code": "...", "description": "..."}\n'
        "- title: a short, clear course name (e.g. 'Software Engineering 1').\n"
        "- code: a short course code like 'CS101' if one is inferable from what they said, "
        "otherwise an empty string -- never invent one.\n"
        "- description: a clean 2-4 sentence rewrite of what the course covers, based only "
        "on what the instructor actually said, polished into clear written English."
    )

    try:
        completion = _client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": description},
            ],
            temperature=0.3,
            max_tokens=300,
        )
        raw = completion.choices[0].message.content.strip()
        raw = re.sub(r"^```(json)?|```$", "", raw, flags=re.MULTILINE).strip()
        data = json.loads(raw)
        return {
            "title": str(data.get("title", "")).strip(),
            "code": str(data.get("code", "")).strip(),
            "description": str(data.get("description", "")).strip(),
        }
    except Exception as e:
        logger.error("draft_course failed: %s", e)
        return {}


def draft_section(description: str, course_title: str = "") -> dict:
    """
    Turns an instructor's rough description of a section (a specific class
    offering) into structured fields they can review and edit before saving.
    Only fills in what was actually said -- never invents a schedule, HOD
    name, delegate, or contact info the instructor didn't mention.
    Returns {} if the AI isn't available or the call fails.
    """
    if _client is None:
        return {}

    course_line = f"This section belongs to the course: {course_title}\n" if course_title else ""

    system_prompt = (
        "You turn an instructor's rough description of a class section into structured "
        "fields. Respond with ONLY a JSON object, no markdown, no explanation, in exactly "
        "this shape:\n"
        '{"name": "...", "hod_name": "...", "delegate_name": "...", "schedule": "...", '
        '"location": "...", "office_hours": "...", "contact_email": "...", "required_materials": "..."}\n\n'
        "CRITICAL RULE: only fill in a field if the instructor actually said something that "
        "maps to it. If they didn't mention a Head of Department, delegate, schedule, location, "
        "office hours, contact email, or materials, leave that field as an empty string. "
        "Never invent a name, time, email, or place that wasn't stated.\n\n"
        "- name: a short label for this specific section/offering (e.g. 'Fall 2026', "
        "'Morning batch', 'Section A') based on what they said, or empty string if unclear.\n"
        "- required_materials: if books/tools/software were mentioned, list them one per line "
        "in this string separated by \\n, otherwise empty string.\n"
        f"{course_line}"
    )

    try:
        completion = _client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": description},
            ],
            temperature=0.2,
            max_tokens=400,
        )
        raw = completion.choices[0].message.content.strip()
        raw = re.sub(r"^```(json)?|```$", "", raw, flags=re.MULTILINE).strip()
        data = json.loads(raw)
        fields = ["name", "hod_name", "delegate_name", "schedule", "location",
                   "office_hours", "contact_email", "required_materials"]
        return {f: str(data.get(f, "")).strip() for f in fields}
    except Exception as e:
        logger.error("draft_section failed: %s", e)
        return {}
