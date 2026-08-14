from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_

from .. import models, auth
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _can_access_class(user: models.User, classroom: models.ClassRoom) -> bool:
    if classroom.instructor_id == user.id:
        return True
    return classroom in user.classrooms


def _class_members(classroom: models.ClassRoom):
    """Everyone who can be @-tagged in this class: the instructor + every enrolled student."""
    members = list(classroom.students)
    if classroom.instructor and classroom.instructor not in members:
        members.append(classroom.instructor)
    return members


@router.get("/classes/{class_id}/members")
def class_members(request: Request, class_id: int, db: Session = Depends(get_db)):
    """JSON list of taggable people in this class, for the @ autocomplete dropdown."""
    user = auth.get_current_user(request, db)
    if not user:
        return JSONResponse({"error": "not authenticated"}, status_code=401)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return JSONResponse({"error": "not found"}, status_code=404)

    members = [
        {"id": m.id, "name": m.name, "is_instructor": m.id == classroom.instructor_id}
        for m in _class_members(classroom)
        if m.id != user.id
    ]
    return JSONResponse({"members": members})


@router.get("/classes/{class_id}/dm", response_class=HTMLResponse)
def dm_inbox(request: Request, class_id: int, db: Session = Depends(get_db)):
    """List of people you've privately messaged (or been messaged by) in this class."""
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    threads = (
        db.query(models.DirectMessage)
        .filter(
            models.DirectMessage.classroom_id == class_id,
            or_(models.DirectMessage.sender_id == user.id, models.DirectMessage.recipient_id == user.id),
        )
        .order_by(models.DirectMessage.created_at.desc())
        .all()
    )

    # collapse to one row per other-person, most recent message + unread count
    by_person = {}
    for m in threads:
        other = m.recipient if m.sender_id == user.id else m.sender
        if other.id not in by_person:
            by_person[other.id] = {"other": other, "last_message": m, "unread": 0}
        if m.recipient_id == user.id and not m.is_read:
            by_person[other.id]["unread"] += 1

    return templates.TemplateResponse(
        "dm_inbox.html",
        {"request": request, "user": user, "classroom": classroom, "conversations": list(by_person.values())},
    )


@router.get("/classes/{class_id}/dm/{other_id}", response_class=HTMLResponse)
def dm_thread(request: Request, class_id: int, other_id: int, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    other = db.query(models.User).filter(models.User.id == other_id).first()
    if not other or not _can_access_class(other, classroom) or other.id == user.id:
        return RedirectResponse(url=f"/classes/{class_id}/group", status_code=303)

    thread = (
        db.query(models.DirectMessage)
        .filter(
            models.DirectMessage.classroom_id == class_id,
            or_(
                and_(models.DirectMessage.sender_id == user.id, models.DirectMessage.recipient_id == other.id),
                and_(models.DirectMessage.sender_id == other.id, models.DirectMessage.recipient_id == user.id),
            ),
        )
        .order_by(models.DirectMessage.created_at.asc())
        .all()
    )

    # mark incoming messages as read now that they've opened the thread
    unread = [m for m in thread if m.recipient_id == user.id and not m.is_read]
    for m in unread:
        m.is_read = True
    if unread:
        db.commit()

    return templates.TemplateResponse(
        "dm_thread.html",
        {"request": request, "user": user, "classroom": classroom, "other": other, "thread": thread},
    )


@router.get("/classes/{class_id}/dm/{other_id}/messages")
def dm_messages(request: Request, class_id: int, other_id: int, after: int = 0, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return JSONResponse({"error": "not authenticated"}, status_code=401)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return JSONResponse({"error": "not found"}, status_code=404)

    new_messages = (
        db.query(models.DirectMessage)
        .filter(
            models.DirectMessage.classroom_id == class_id,
            models.DirectMessage.id > after,
            or_(
                and_(models.DirectMessage.sender_id == user.id, models.DirectMessage.recipient_id == other_id),
                and_(models.DirectMessage.sender_id == other_id, models.DirectMessage.recipient_id == user.id),
            ),
        )
        .order_by(models.DirectMessage.created_at.asc())
        .all()
    )
    unread = [m for m in new_messages if m.recipient_id == user.id and not m.is_read]
    for m in unread:
        m.is_read = True
    if unread:
        db.commit()

    return JSONResponse({
        "messages": [
            {"id": m.id, "content": m.content, "is_mine": m.sender_id == user.id, "created_at": m.created_at.isoformat()}
            for m in new_messages
        ]
    })


@router.post("/classes/{class_id}/dm/{other_id}/send")
def dm_send(request: Request, class_id: int, other_id: int, message: str = Form(...), db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    other = db.query(models.User).filter(models.User.id == other_id).first()
    if not classroom or not other or not _can_access_class(user, classroom) or not _can_access_class(other, classroom):
        return JSONResponse({"error": "not found"}, status_code=404)

    is_ajax = request.headers.get("x-requested-with") == "fetch"
    message = message.strip()
    if message:
        dm = models.DirectMessage(classroom_id=class_id, sender_id=user.id, recipient_id=other_id, content=message)
        db.add(dm)
        db.commit()

    if is_ajax:
        return JSONResponse({"ok": True})
    return RedirectResponse(url=f"/classes/{class_id}/dm/{other_id}", status_code=303)
