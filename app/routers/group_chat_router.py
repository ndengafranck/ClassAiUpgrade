from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth, ai_engine
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _can_access_class(user: models.User, classroom: models.ClassRoom) -> bool:
    if classroom.instructor_id == user.id:
        return True
    return classroom in user.classrooms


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


@router.post("/classes/{class_id}/group/send")
def group_send(request: Request, class_id: int, message: str = Form(...), db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    message = message.strip()
    if message:
        db.add(models.GroupMessage(classroom_id=class_id, sender_id=user.id, content=message, is_ai=False))
        db.commit()

        # "@ai <question>" or "/ai <question>" pulls the AI into the group thread publicly
        lowered = message.lower()
        if lowered.startswith("@ai") or lowered.startswith("/ai"):
            question = message.split(" ", 1)[1].strip() if " " in message else ""
            if question:
                answer = ai_engine.answer_query(db, classroom, question, history=[])
                db.add(models.GroupMessage(classroom_id=class_id, sender_id=None, content=answer, is_ai=True))
                db.commit()

    return RedirectResponse(url=f"/classes/{class_id}/group", status_code=303)
