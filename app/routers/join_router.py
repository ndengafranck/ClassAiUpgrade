import io
import qrcode

from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse, HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _do_join(request: Request, code: str, db: Session):
    """
    Shared join logic used by both the QR/link route and the typed-code form.
    - Not logged in -> send to sign-up with the code pre-filled.
    - Logged in as a student -> enroll them right away (they can join many classes,
      any time, not just at sign-up).
    - Logged in as an instructor -> instructors don't join classes, back to dashboard.
    """
    classroom = db.query(models.ClassRoom).filter(
        models.ClassRoom.join_code == code.strip().upper()
    ).first()
    if not classroom:
        return templates.TemplateResponse(
            "join_invalid.html", {"request": request, "code": code}
        )

    user = auth.get_current_user(request, db)

    if not user:
        return RedirectResponse(url=f"/signup?join_code={code.strip().upper()}", status_code=303)

    if user.role != models.Role.STUDENT:
        return RedirectResponse(url="/dashboard", status_code=303)

    if classroom not in user.classrooms:
        user.classrooms.append(classroom)
        db.commit()

    return RedirectResponse(url=f"/classes/{classroom.id}", status_code=303)


@router.get("/join/{code}")
def join_by_code(request: Request, code: str, db: Session = Depends(get_db)):
    """Handles a scanned QR code or a typed join link (e.g. from a share page)."""
    return _do_join(request, code, db)


@router.get("/join", response_class=HTMLResponse)
def join_form(request: Request, db: Session = Depends(get_db)):
    """A plain form for a student who has a code but no link/QR to scan."""
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    if user.role != models.Role.STUDENT:
        return RedirectResponse(url="/dashboard", status_code=303)
    return templates.TemplateResponse("join_form.html", {"request": request, "user": user, "error": None})


@router.post("/join")
def join_submit(request: Request, code: str = Form(...), db: Session = Depends(get_db)):
    if not code.strip():
        return templates.TemplateResponse(
            "join_form.html", {"request": request, "user": auth.get_current_user(request, db), "error": "Enter a join code."}
        )
    return _do_join(request, code, db)


def _can_access_class(user: models.User, classroom: models.ClassRoom) -> bool:
    if classroom.instructor_id == user.id:
        return True
    return classroom in user.classrooms


@router.get("/classes/{class_id}/share", response_class=HTMLResponse)
def share_class(request: Request, class_id: int, db: Session = Depends(get_db)):
    """Share page with QR code + join code — available to the instructor AND any enrolled student."""
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    join_url = str(request.base_url) + f"join/{classroom.join_code}"
    return templates.TemplateResponse(
        "class_share.html",
        {"request": request, "user": user, "classroom": classroom, "join_url": join_url},
    )


@router.get("/classes/{class_id}/qrcode.png")
def class_qrcode(request: Request, class_id: int, db: Session = Depends(get_db)):
    """Generates a QR code PNG that encodes this class's join link.
    Available to the instructor AND any student already enrolled, so students
    can pull other students into a class they're already part of."""
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not classroom or not _can_access_class(user, classroom):
        return RedirectResponse(url="/dashboard", status_code=303)

    join_url = str(request.base_url) + f"join/{classroom.join_code}"

    img = qrcode.make(join_url, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")
