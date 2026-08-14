from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth, ai_engine, typing_state
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _can_access_class(user: models.User, classroom: models.ClassRoom) -> bool:
    if classroom.instructor_id == user.id:
        return True
    return classroom in user.classrooms


def _serialize(m: models.GroupMessage, current_user_id: int) -> dict:
    return {
        "id": m.id,
        "content": m.content,
        "is_ai": m.is_ai,
        "is_mine": (m.sender_id == current_user_id) if not m.is_ai else False,
        "sender_name": "ClassAI" if m.is_ai else (m.sender.name if m.sender else "Unknown"),
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


@router.get("/classes/{class_id}/group", response_class=HTMLResponse)
def group_chat(request: Request, class_id: int, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    thread = (
        db.query(models.GroupMessage)
        .filter(models.GroupMessage.classroom_id == class_id)
        .order_by(models.GroupMessage.created_at.asc())
        .all()
    )
    return templates.TemplateResponse(
        "group_chat.html",
        {"request": request, "user": user, "classroom": classroom, "thread": thread},
    )


@router.get("/classes/{class_id}/group/messages")
def group_messages(request: Request, class_id: int, after: int = 0, db: Session = Depends(get_db)):
    """JSON polling endpoint: returns messages with id > `after`, for live updates without a full reload."""
    user = auth.get_current_user(request, db)
    if not user:
        return JSONResponse({"error": "not authenticated"}, status_code=401)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return JSONResponse({"error": "not found"}, status_code=404)

    new_messages = (
        db.query(models.GroupMessage)
        .filter(models.GroupMessage.classroom_id == class_id, models.GroupMessage.id > after)
        .order_by(models.GroupMessage.created_at.asc())
        .all()
    )
    return JSONResponse({"messages": [_serialize(m, user.id) for m in new_messages]})


@router.post("/classes/{class_id}/group/typing")
def group_typing(request: Request, class_id: int, db: Session = Depends(get_db)):
    """Called periodically by the frontend while a user has text in the
    message box, so others see a live 'X is typing...' bubble."""
    user = auth.get_current_user(request, db)
    if not user:
        return JSONResponse({"error": "not authenticated"}, status_code=401)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return JSONResponse({"error": "not found"}, status_code=404)

    typing_state.mark_typing(class_id, user.id, user.name)
    return JSONResponse({"ok": True})


@router.get("/classes/{class_id}/group/typing")
def group_typing_status(request: Request, class_id: int, db: Session = Depends(get_db)):
    """Polled by the frontend to know who (besides you) is currently typing."""
    user = auth.get_current_user(request, db)
    if not user:
        return JSONResponse({"error": "not authenticated"}, status_code=401)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return JSONResponse({"error": "not found"}, status_code=404)

    names = typing_state.get_typing_names(class_id, exclude_user_id=user.id)
    return JSONResponse({"typing": names})


@router.post("/classes/{class_id}/group/send")
def group_send(request: Request, class_id: int, message: str = Form(...), db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    is_ajax = request.headers.get("x-requested-with") == "fetch"
    last_id = 0

    message = message.strip()
    if message:
        sent = models.GroupMessage(classroom_id=class_id, sender_id=user.id, content=message, is_ai=False)
        db.add(sent)
        db.commit()
        db.refresh(sent)
        last_id = sent.id

        # "@ai <question>" or "/ai <question>" pulls the AI into the group thread publicly
        lowered = message.lower()
        if lowered.startswith("@ai") or lowered.startswith("/ai"):
            question = message.split(" ", 1)[1].strip() if " " in message else ""
            if question:
                answer = ai_engine.answer_query(db, classroom, question, history=[])
                ai_msg = models.GroupMessage(classroom_id=class_id, sender_id=None, content=answer, is_ai=True)
                db.add(ai_msg)
                db.commit()
                db.refresh(ai_msg)
                last_id = ai_msg.id

    if is_ajax:
        return JSONResponse({"ok": True, "last_id": last_id})
    return RedirectResponse(url=f"/classes/{class_id}/group", status_code=303)
