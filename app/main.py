from fastapi import FastAPI, Request, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from . import auth
from .routers import auth_router, dashboard_router, chat_router, join_router, group_chat_router, feedback_router, dm_router

Base.metadata.create_all(bind=engine)

app = FastAPI(title="ClassAI")

app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

app.include_router(auth_router.router)
app.include_router(dashboard_router.router)
app.include_router(chat_router.router)
app.include_router(join_router.router)
app.include_router(group_chat_router.router)
app.include_router(feedback_router.router)
app.include_router(dm_router.router)


@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    user = auth.get_current_user(request, db)
    if user:
        return RedirectResponse(url="/dashboard", status_code=303)
    return templates.TemplateResponse("home.html", {"request": request})
