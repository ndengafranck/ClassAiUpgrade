from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/signup", response_class=HTMLResponse)
def signup_form(request: Request, join_code: str = ""):
    return templates.TemplateResponse(
        "signup.html", {"request": request, "error": None, "join_code": join_code}
    )


@router.post("/signup")
def signup(
    request: Request,
    role: str = Form(...),
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    org_name: str = Form(None),
    join_code: str = Form(None),
    db: Session = Depends(get_db),
):
    existing = db.query(models.User).filter(models.User.email == email.lower().strip()).first()
    if existing:
        return templates.TemplateResponse(
            "signup.html", {"request": request, "error": "An account with that email already exists."}
        )

    if role == "instructor":
        if not org_name:
            return templates.TemplateResponse(
                "signup.html", {"request": request, "error": "Organization/school name is required for instructors."}
            )
        org = models.Organization(name=org_name.strip())
        db.add(org)
        db.flush()  # get org.id

        user = models.User(
            org_id=org.id,
            name=name.strip(),
            email=email.lower().strip(),
            password_hash=auth.hash_password(password),
            role=models.Role.INSTRUCTOR,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        resp = RedirectResponse(url="/dashboard", status_code=303)
        resp.set_cookie(auth.SESSION_COOKIE, auth.create_session_token(user.id),
                         max_age=auth.SESSION_MAX_AGE, httponly=True)
        return resp

    elif role == "student":
        if not join_code:
            return templates.TemplateResponse(
                "signup.html", {"request": request, "error": "A class join code is required for students."}
            )
        classroom = db.query(models.ClassRoom).filter(
            models.ClassRoom.join_code == join_code.strip().upper()
        ).first()
        if not classroom:
            return templates.TemplateResponse(
                "signup.html", {"request": request, "error": "That join code doesn't match any class."}
            )

        user = models.User(
            org_id=classroom.org_id,
            name=name.strip(),
            email=email.lower().strip(),
            password_hash=auth.hash_password(password),
            role=models.Role.STUDENT,
        )
        user.classrooms.append(classroom)
        db.add(user)
        db.commit()
        db.refresh(user)

        resp = RedirectResponse(url=f"/classes/{classroom.id}", status_code=303)
        resp.set_cookie(auth.SESSION_COOKIE, auth.create_session_token(user.id),
                         max_age=auth.SESSION_MAX_AGE, httponly=True)
        return resp

    return templates.TemplateResponse("signup.html", {"request": request, "error": "Invalid role."})


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})


@router.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == email.lower().strip()).first()
    if not user or not auth.verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            "login.html", {"request": request, "error": "Incorrect email or password."}
        )

    resp = RedirectResponse(url="/dashboard", status_code=303)
    resp.set_cookie(auth.SESSION_COOKIE, auth.create_session_token(user.id),
                     max_age=auth.SESSION_MAX_AGE, httponly=True)
    return resp


@router.get("/logout")
def logout():
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie(auth.SESSION_COOKIE)
    return resp
