from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth, ai_engine
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _user_can_access(user: models.User, classroom: models.ClassRoom) -> bool:
    if classroom.instructor_id == user.id:
        return True
    return classroom in user.classrooms


@router.get("/classes/{class_id}", response_class=HTMLResponse)
def class_chat(request: Request, class_id: int, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _user_can_access(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    history = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.classroom_id == class_id, models.ChatMessage.user_id == user.id)
        .order_by(models.ChatMessage.created_at.asc())
        .all()
    )
    return templates.TemplateResponse(
        "chat.html", {"request": request, "user": user, "classroom": classroom, "history": history}
    )


@router.post("/classes/{class_id}/ask")
def ask(request: Request, class_id: int, question: str = Form(...), db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _user_can_access(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    is_ajax = request.headers.get("x-requested-with") == "fetch"
    question = question.strip()
    answer = None

    if question:
        history = (
            db.query(models.ChatMessage)
            .filter(models.ChatMessage.classroom_id == class_id, models.ChatMessage.user_id == user.id)
            .order_by(models.ChatMessage.created_at.asc())
            .all()
        )

        db.add(models.ChatMessage(classroom_id=class_id, user_id=user.id, role="user", content=question))
        db.commit()

        # This call blocks until the AI responds -- the frontend shows a
        # "typing..." indicator for exactly this duration when using AJAX.
        answer = ai_engine.answer_query(db, classroom, question, history)

        db.add(models.ChatMessage(classroom_id=class_id, user_id=user.id, role="assistant", content=answer))
        db.commit()

    if is_ajax:
        return JSONResponse({"ok": True, "answer": answer})
    return RedirectResponse(url=f"/classes/{class_id}", status_code=303)
