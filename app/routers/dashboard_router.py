import datetime
from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import models, auth, ai_engine
from ..database import get_db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _parse_date(value: str):
    if not value:
        return None
    try:
        return datetime.datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    if user.role == models.Role.INSTRUCTOR or user.role == models.Role.ADMIN:
        courses = db.query(models.Course).filter(models.Course.instructor_id == user.id).all()
        return templates.TemplateResponse(
            "dashboard_instructor.html", {"request": request, "user": user, "courses": courses}
        )
    else:
        return templates.TemplateResponse(
            "dashboard_student.html", {"request": request, "user": user, "classrooms": user.classrooms}
        )


# ---------------------------------------------------------------------------
# Courses: what an instructor teaches. A course holds no schedule/join-code
# of its own -- those live on its Sections (ClassRoom rows) below.
# ---------------------------------------------------------------------------

@router.get("/dashboard/courses/new", response_class=HTMLResponse)
def new_course_form(request: Request, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user or user.role == models.Role.STUDENT:
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse("course_form.html", {"request": request, "user": user})


@router.post("/dashboard/courses/ai-draft")
def ai_draft_course(request: Request, description: str = Form(...), db: Session = Depends(get_db)):
    """Instructor describes the course in plain language; AI drafts the fields
    for review. Nothing is saved here -- the instructor still reviews and
    clicks Create on the real form."""
    user = auth.get_current_user(request, db)
    if not user or user.role == models.Role.STUDENT:
        return JSONResponse({"error": "not authorized"}, status_code=401)

    description = description.strip()
    if not description:
        return JSONResponse({"error": "Describe the course first."}, status_code=400)

    draft = ai_engine.draft_course(description)
    if not draft or not draft.get("title"):
        return JSONResponse(
            {"error": "Couldn't generate a draft -- AI may not be connected. Fill the form manually."},
            status_code=200,
        )
    return JSONResponse({"draft": draft})


@router.post("/dashboard/courses/new")
def create_course(
    request: Request,
    title: str = Form(...),
    code: str = Form(""),
    description: str = Form(""),
    db: Session = Depends(get_db),
):
    user = auth.get_current_user(request, db)
    if not user or user.role == models.Role.STUDENT:
        return RedirectResponse(url="/login", status_code=303)

    course = models.Course(
        org_id=user.org_id,
        instructor_id=user.id,
        title=title.strip(),
        code=code.strip(),
        description=description.strip(),
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return RedirectResponse(url=f"/dashboard/courses/{course.id}", status_code=303)


@router.get("/dashboard/courses/{course_id}", response_class=HTMLResponse)
def course_detail(request: Request, course_id: int, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    course = db.query(models.Course).filter(
        models.Course.id == course_id, models.Course.instructor_id == user.id
    ).first()
    if not course:
        return RedirectResponse(url="/dashboard", status_code=303)
    return templates.TemplateResponse(
        "course_detail.html", {"request": request, "user": user, "course": course}
    )


# ---------------------------------------------------------------------------
# Sections: a specific offering of a course (its own schedule, join code,
# students, assignments). Stored as ClassRoom rows.
# ---------------------------------------------------------------------------

@router.post("/dashboard/courses/{course_id}/sections/ai-draft")
def ai_draft_section(request: Request, course_id: int, description: str = Form(...), db: Session = Depends(get_db)):
    """Instructor describes the section in plain language; AI drafts the fields
    for review. Nothing is saved here -- still needs the real form + Create click."""
    user = auth.get_current_user(request, db)
    if not user or user.role == models.Role.STUDENT:
        return JSONResponse({"error": "not authorized"}, status_code=401)

    course = db.query(models.Course).filter(
        models.Course.id == course_id, models.Course.instructor_id == user.id
    ).first()
    if not course:
        return JSONResponse({"error": "course not found"}, status_code=404)

    description = description.strip()
    if not description:
        return JSONResponse({"error": "Describe the section first."}, status_code=400)

    draft = ai_engine.draft_section(description, course_title=course.title)
    if not draft:
        return JSONResponse(
            {"error": "Couldn't generate a draft -- AI may not be connected. Fill the form manually."},
            status_code=200,
        )
    return JSONResponse({"draft": draft})


@router.get("/dashboard/courses/{course_id}/sections/new", response_class=HTMLResponse)
def new_section_form(request: Request, course_id: int, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user or user.role == models.Role.STUDENT:
        return RedirectResponse(url="/login", status_code=303)
    course = db.query(models.Course).filter(
        models.Course.id == course_id, models.Course.instructor_id == user.id
    ).first()
    if not course:
        return RedirectResponse(url="/dashboard", status_code=303)
    return templates.TemplateResponse(
        "class_form.html", {"request": request, "user": user, "classroom": None, "course": course}
    )


@router.post("/dashboard/courses/{course_id}/sections/new")
def create_section(
    request: Request,
    course_id: int,
    name: str = Form(...),
    hod_name: str = Form(""),
    delegate_name: str = Form(""),
    schedule: str = Form(""),
    location: str = Form(""),
    syllabus_link: str = Form(""),
    office_hours: str = Form(""),
    contact_email: str = Form(""),
    required_materials: str = Form(""),
    db: Session = Depends(get_db),
):
    user = auth.get_current_user(request, db)
    if not user or user.role == models.Role.STUDENT:
        return RedirectResponse(url="/login", status_code=303)
    course = db.query(models.Course).filter(
        models.Course.id == course_id, models.Course.instructor_id == user.id
    ).first()
    if not course:
        return RedirectResponse(url="/dashboard", status_code=303)

    classroom = models.ClassRoom(
        org_id=user.org_id,
        instructor_id=user.id,
        course_id=course.id,
        name=name.strip(),
        hod_name=hod_name.strip(),
        delegate_name=delegate_name.strip(),
        schedule=schedule.strip(),
        location=location.strip(),
        syllabus_link=syllabus_link.strip(),
        office_hours=office_hours.strip(),
        contact_email=contact_email.strip(),
        required_materials=required_materials.strip(),
    )
    db.add(classroom)
    db.commit()
    db.refresh(classroom)
    return RedirectResponse(url=f"/dashboard/classes/{classroom.id}", status_code=303)


@router.get("/dashboard/classes/{class_id}", response_class=HTMLResponse)
def manage_class(request: Request, class_id: int, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    classroom = db.query(models.ClassRoom).filter(
        models.ClassRoom.id == class_id, models.ClassRoom.instructor_id == user.id
    ).first()
    if not classroom:
        return RedirectResponse(url="/dashboard", status_code=303)
    return templates.TemplateResponse(
        "class_manage.html", {"request": request, "user": user, "classroom": classroom}
    )


@router.post("/dashboard/classes/{class_id}/update")
def update_class(
    request: Request,
    class_id: int,
    name: str = Form(...),
    hod_name: str = Form(""),
    delegate_name: str = Form(""),
    schedule: str = Form(""),
    location: str = Form(""),
    syllabus_link: str = Form(""),
    office_hours: str = Form(""),
    contact_email: str = Form(""),
    required_materials: str = Form(""),
    db: Session = Depends(get_db),
):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    classroom = db.query(models.ClassRoom).filter(
        models.ClassRoom.id == class_id, models.ClassRoom.instructor_id == user.id
    ).first()
    if not classroom:
        return RedirectResponse(url="/dashboard", status_code=303)

    classroom.name = name.strip()
    classroom.hod_name = hod_name.strip()
    classroom.delegate_name = delegate_name.strip()
    classroom.schedule = schedule.strip()
    classroom.location = location.strip()
    classroom.syllabus_link = syllabus_link.strip()
    classroom.office_hours = office_hours.strip()
    classroom.contact_email = contact_email.strip()
    classroom.required_materials = required_materials.strip()
    db.commit()
    return RedirectResponse(url=f"/dashboard/classes/{class_id}", status_code=303)


@router.post("/dashboard/classes/{class_id}/assignments")
def add_assignment(
    request: Request, class_id: int, name: str = Form(...), due_date: str = Form(""), db: Session = Depends(get_db)
):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    classroom = db.query(models.ClassRoom).filter(
        models.ClassRoom.id == class_id, models.ClassRoom.instructor_id == user.id
    ).first()
    if not classroom:
        return RedirectResponse(url="/dashboard", status_code=303)

    db.add(models.Assignment(classroom_id=class_id, name=name.strip(), due_date=_parse_date(due_date)))
    db.commit()
    return RedirectResponse(url=f"/dashboard/classes/{class_id}", status_code=303)


@router.post("/dashboard/classes/{class_id}/dates")
def add_important_date(
    request: Request, class_id: int, description: str = Form(...), date: str = Form(""), db: Session = Depends(get_db)
):
    user = auth.get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    classroom = db.query(models.ClassRoom).filter(
        models.ClassRoom.id == class_id, models.ClassRoom.instructor_id == user.id
    ).first()
    if not classroom:
        return RedirectResponse(url="/dashboard", status_code=303)

    db.add(models.ImportantDate(classroom_id=class_id, description=description.strip(), date=_parse_date(date)))
    db.commit()
    return RedirectResponse(url=f"/dashboard/classes/{class_id}", status_code=303)
