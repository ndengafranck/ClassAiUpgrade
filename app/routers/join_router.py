import io
import qrcode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/join/{code}")
def join_by_code(request: Request, code: str, db: Session = Depends(get_db)):
    """
    Handles both a scanned QR code and a typed join link.
    - Not logged in -> send to sign-up with the code pre-filled.
    - Logged in as a student -> enroll them right away (they can join many classes).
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
        return RedirectResponse(url=f"/signup?join_code={classroom.join_code}", status_code=303)

    if user.role != models.Role.STUDENT:
        return RedirectResponse(url="/dashboard", status_code=303)

    if classroom not in user.classrooms:
        user.classrooms.append(classroom)
        db.commit()

    return RedirectResponse(url=f"/classes/{classroom.id}", status_code=303)


@router.get("/dashboard/classes/{class_id}/qrcode.png")
def class_qrcode(request: Request, class_id: int, db: Session = Depends(get_db)):
    """Generates a QR code PNG that encodes this class's join link."""
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    classroom = db.query(models.ClassRoom).filter(
        models.ClassRoom.id == class_id, models.ClassRoom.instructor_id == user.id
    ).first()
    if not classroom:
        return RedirectResponse(url="/dashboard", status_code=303)

    join_url = str(request.base_url) + f"join/{classroom.join_code}"

    img = qrcode.make(join_url, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")
