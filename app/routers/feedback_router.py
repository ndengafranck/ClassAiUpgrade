from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth, email_service
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/feedback", response_class=HTMLResponse)
def feedback_form(request: Request, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    return templates.TemplateResponse(
        "feedback.html", {"request": request, "user": user, "sent": False}
    )


@router.post("/feedback", response_class=HTMLResponse)
def submit_feedback(
    request: Request,
    message: str = Form(...),
    name: str = Form(""),
    email: str = Form(""),
    db: Session = Depends(get_db),
):
    user = auth.get_current_user(request, db)
    message = message.strip()

    if not message:
        return templates.TemplateResponse(
            "feedback.html",
            {"request": request, "user": user, "sent": False, "error": "Please write your feedback first."},
        )

    display_name = (name.strip() or (user.name if user else ""))
    display_email = (email.strip() or (user.email if user else ""))

    # Always save to the database first -- feedback is never lost even if
    # the email step below fails or isn't configured yet.
    db.add(models.Feedback(
        user_id=user.id if user else None,
        name=display_name,
        email=display_email,
        message=message,
    ))
    db.commit()

    email_service.send_admin_notification(display_name, display_email, message)
    email_service.send_submitter_confirmation(display_name, display_email)

    return templates.TemplateResponse(
        "feedback.html", {"request": request, "user": user, "sent": True}
    )
