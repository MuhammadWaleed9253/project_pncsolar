import os
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Depends, Form, HTTPException, UploadFile, File
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import Optional, List

from database import get_db, engine, Base
from models import Project, Stage, Notification, SiteActivity, SiteActivityImage, Review
from seed import seed_if_empty, ACTIVITY_TYPES, STAGE_TEMPLATE
from pnc_auth import (
    ADMIN_USERNAME,
    ADMIN_PASSWORD_HASH,
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE,
    hash_password,
    verify_password,
    sign_session,
    verify_session,
)

app = FastAPI()
templates = Jinja2Templates(directory="frontend")

UPLOAD_DIR = os.path.join("frontend", "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory="frontend/static"), name="static")

Base.metadata.create_all(bind=engine)
seed_if_empty()

ACTIVITY_LABELS = {
    "site_survey": "Site Survey",
    "structure": "Structure Installation",
    "electrical": "Electrical Installation",
}
APPROVABLE_TYPES = {"structure", "electrical"}

ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _get_session(request: Request) -> Optional[dict]:
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if not cookie:
        return None
    return verify_session(cookie)


def _auth_guard(request: Request, required_role: str, project_id: Optional[int] = None):
    """
    Returns a RedirectResponse if the request is not authorized for the
    given role, or None if it's fine to proceed.

    required_role == "admin"    -> must be logged in as admin.
    required_role == "customer" -> must be logged in as admin (can view any
                                    project) OR as the customer who owns
                                    `project_id`.
    """
    session = _get_session(request)
    if not session:
        return RedirectResponse(url=f"/login?next={request.url.path}")

    if required_role == "admin":
        if session.get("role") != "admin":
            return RedirectResponse(url="/login")
        return None

    if required_role == "customer":
        if session.get("role") == "admin":
            return None
        if session.get("role") == "customer" and session.get("project_id") == project_id:
            return None
        return RedirectResponse(url="/login")

    return RedirectResponse(url="/login")


def _save_upload(file: UploadFile, project_id: int, activity_type: str) -> str:
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_IMAGE_EXT:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext or 'unknown'}")

    folder = os.path.join(UPLOAD_DIR, str(project_id), activity_type)
    os.makedirs(folder, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{ext}"
    dest_path = os.path.join(folder, filename)

    with open(dest_path, "wb") as out:
        out.write(file.file.read())

    # web-servable path
    return f"/static/uploads/{project_id}/{activity_type}/{filename}"


def _get_activities_by_type(project: Project):
    return {a.activity_type: a for a in project.site_activities}


def _serialize_activity(activity: SiteActivity, db: Session):
    review = (
        db.query(Review)
        .filter(Review.activity_id == activity.id, Review.review_type == "activity")
        .order_by(Review.created_at.desc())
        .first()
        if activity else None
    )
    return {
        "id": activity.id,
        "type": activity.activity_type,
        "label": ACTIVITY_LABELS[activity.activity_type],
        "status": activity.status,
        "approvable": activity.activity_type in APPROVABLE_TYPES,
        "images": [
            {"url": img.file_path, "type": img.image_type, "caption": img.caption}
            for img in activity.images
        ],
        "review": {"rating": review.rating, "comment": review.comment} if review else None,
    }


# ---------------------------------------------------------------------------
# PUBLIC SITE / AUTH
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def homepage(request: Request):
    session = _get_session(request)
    return templates.TemplateResponse(
        request=request,
        name="pnc_solar.html",
        context={"session": session},
    )


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: Optional[str] = None, next: str = "/dashboard"):
    session = _get_session(request)
    if session:
        if session.get("role") == "admin":
            return RedirectResponse(url="/manager")
        return RedirectResponse(url=f"/dashboard/{session.get('project_id')}")

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": error, "next": next},
    )


@app.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form("/dashboard"),
    db: Session = Depends(get_db),
):
    clean_username = username.strip()

    # Admin login
    if clean_username.lower() == ADMIN_USERNAME and verify_password(password, ADMIN_PASSWORD_HASH):
        resp = RedirectResponse(url="/manager", status_code=303)
        resp.set_cookie(
            SESSION_COOKIE_NAME, sign_session({"role": "admin"}),
            httponly=True, max_age=SESSION_MAX_AGE, samesite="lax",
        )
        return resp

    # Customer login
    project = db.query(Project).filter(Project.username == clean_username).first()
    if project and project.password_hash and verify_password(password, project.password_hash):
        destination = next if next and next != "/dashboard" else f"/dashboard/{project.id}"
        resp = RedirectResponse(url=destination, status_code=303)
        resp.set_cookie(
            SESSION_COOKIE_NAME, sign_session({"role": "customer", "project_id": project.id}),
            httponly=True, max_age=SESSION_MAX_AGE, samesite="lax",
        )
        return resp

    return RedirectResponse(url=f"/login?error=1&next={next}", status_code=303)


@app.get("/logout")
async def logout():
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


# ---------------------------------------------------------------------------
# CLIENT-FACING DASHBOARD
# ---------------------------------------------------------------------------

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_default(request: Request, db: Session = Depends(get_db)):
    session = _get_session(request)
    if not session:
        return RedirectResponse(url="/login?next=/dashboard")

    if session.get("role") == "customer":
        return RedirectResponse(url=f"/dashboard/{session.get('project_id')}")

    project = db.query(Project).filter(Project.is_active == 1).order_by(Project.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="No active projects found.")
    return RedirectResponse(url=f"/dashboard/{project.id}")


@app.get("/dashboard/{project_id}", response_class=HTMLResponse)
async def get_dashboard(project_id: int, request: Request, db: Session = Depends(get_db)):
    guard = _auth_guard(request, "customer", project_id)
    if guard:
        return guard

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    stages = sorted(project.stages, key=lambda s: s.order_index)

    alerts = (
        db.query(Notification)
        .filter(or_(Notification.project_id == project.id, Notification.project_id.is_(None)))
        .order_by(Notification.created_at.desc())
        .all()
    )

    activities_by_type = _get_activities_by_type(project)
    activities = [
        _serialize_activity(activities_by_type.get(t), db) if activities_by_type.get(t) else None
        for t in ACTIVITY_TYPES
    ]
    activities = [a for a in activities if a is not None]

    approvable = [a for a in activities if a["approvable"]]
    all_approved = len(approvable) > 0 and all(a["status"] == "approved" for a in approvable)

    overall_review = None
    if project.is_completed:
        overall_review = (
            db.query(Review)
            .filter(Review.project_id == project.id, Review.review_type == "overall")
            .order_by(Review.created_at.desc())
            .first()
        )

    customer_data = {
        "name": project.customer_name,
        "type": project.customer_type,
        "email": project.customer_email,
        "phone": project.customer_phone,
    }
    stage_data = [{"name": s.name, "status": s.status} for s in stages]
    alert_data = [
        {"message": a.message, "timestamp": a.created_at.strftime("%b %d, %Y %I:%M %p") if a.created_at else ""}
        for a in alerts
    ]

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "project_id": project.id,
            "customer": customer_data,
            "project_stages": stage_data,
            "notifications": alert_data,
            "activities": activities,
            "all_approved": all_approved,
            "is_completed": bool(project.is_completed),
            "overall_review": (
                {"rating": overall_review.rating, "comment": overall_review.comment}
                if overall_review else None
            ),
        },
    )


@app.post("/dashboard/{project_id}/activities/{activity_type}/approve")
async def approve_activity(project_id: int, activity_type: str, request: Request, db: Session = Depends(get_db)):
    guard = _auth_guard(request, "customer", project_id)
    if guard:
        return guard

    if activity_type not in APPROVABLE_TYPES:
        raise HTTPException(status_code=400, detail="This activity type cannot be approved.")

    activity = (
        db.query(SiteActivity)
        .filter(SiteActivity.project_id == project_id, SiteActivity.activity_type == activity_type)
        .first()
    )
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found.")

    activity.status = "approved"
    activity.approved_at = datetime.now(timezone.utc)
    db.commit()
    return RedirectResponse(url=f"/dashboard/{project_id}#activities", status_code=303)


@app.post("/dashboard/{project_id}/activities/{activity_type}/review")
async def submit_activity_review(
    project_id: int,
    activity_type: str,
    request: Request,
    rating: int = Form(...),
    comment: str = Form(""),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "customer", project_id)
    if guard:
        return guard

    if activity_type not in APPROVABLE_TYPES:
        raise HTTPException(status_code=400, detail="This activity type cannot be reviewed.")
    if not (1 <= rating <= 5):
        raise HTTPException(status_code=400, detail="Rating must be between 1 and 5.")

    activity = (
        db.query(SiteActivity)
        .filter(SiteActivity.project_id == project_id, SiteActivity.activity_type == activity_type)
        .first()
    )
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found.")

    # one review per activity — update if it already exists
    existing = (
        db.query(Review)
        .filter(Review.activity_id == activity.id, Review.review_type == "activity")
        .first()
    )
    if existing:
        existing.rating = rating
        existing.comment = comment.strip()
    else:
        db.add(Review(
            project_id=project_id, activity_id=activity.id,
            review_type="activity", rating=rating, comment=comment.strip(),
        ))
    db.commit()
    return RedirectResponse(url=f"/dashboard/{project_id}#activities", status_code=303)


@app.post("/dashboard/{project_id}/complete")
async def mark_project_complete(project_id: int, request: Request, db: Session = Depends(get_db)):
    guard = _auth_guard(request, "customer", project_id)
    if guard:
        return guard

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    approvable = [a for a in project.site_activities if a.activity_type in APPROVABLE_TYPES]
    if not approvable or not all(a.status == "approved" for a in approvable):
        raise HTTPException(status_code=400, detail="All approvable work must be approved first.")

    project.is_completed = 1
    project.completed_at = datetime.now(timezone.utc)
    db.commit()
    return RedirectResponse(url=f"/dashboard/{project_id}#complete", status_code=303)


@app.post("/dashboard/{project_id}/review/overall")
async def submit_overall_review(
    project_id: int,
    request: Request,
    rating: int = Form(...),
    comment: str = Form(""),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "customer", project_id)
    if guard:
        return guard

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not project.is_completed:
        raise HTTPException(status_code=400, detail="Project must be marked complete first.")
    if not (1 <= rating <= 5):
        raise HTTPException(status_code=400, detail="Rating must be between 1 and 5.")

    existing = (
        db.query(Review)
        .filter(Review.project_id == project_id, Review.review_type == "overall")
        .first()
    )
    if existing:
        existing.rating = rating
        existing.comment = comment.strip()
    else:
        db.add(Review(
            project_id=project_id, activity_id=None,
            review_type="overall", rating=rating, comment=comment.strip(),
        ))
    db.commit()
    return RedirectResponse(url=f"/dashboard/{project_id}#complete", status_code=303)


# ---------------------------------------------------------------------------
# MANAGER PANEL
# ---------------------------------------------------------------------------

@app.get("/manager", response_class=HTMLResponse)
async def manager_home(request: Request, filter: str = "current", db: Session = Depends(get_db)):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    query = db.query(Project)
    if filter == "current":
        query = query.filter(Project.is_active == 1, Project.is_completed == 0)
    projects = query.order_by(Project.id).all()

    project_rows = []
    for p in projects:
        stages = sorted(p.stages, key=lambda s: s.order_index)
        total = len(stages)
        completed = sum(1 for s in stages if s.status == "completed")
        active_stage = next((s.name for s in stages if s.status == "active"), None)
        project_rows.append({
            "id": p.id,
            "customer_name": p.customer_name,
            "customer_type": p.customer_type,
            "is_active": p.is_active,
            "is_completed": p.is_completed,
            "total": total,
            "completed": completed,
            "percent": round((completed / total) * 100) if total else 0,
            "active_stage": active_stage,
        })

    all_notifications = (
        db.query(Notification)
        .order_by(Notification.created_at.desc())
        .all()
    )
    notification_rows = [
        {
            "id": n.id,
            "message": n.message,
            "created_at": n.created_at.strftime("%b %d, %Y %I:%M %p") if n.created_at else "",
            "project_name": n.project.customer_name if n.project_id else "All Projects",
        }
        for n in all_notifications
    ]

    return templates.TemplateResponse(
        request=request,
        name="manager.html",
        context={
            "view": "home",
            "projects": project_rows,
            "filter": filter,
            "all_notifications": notification_rows,
        },
    )


@app.post("/manager/clients/add")
async def add_client(
    request: Request,
    customer_name: str = Form(...),
    customer_email: str = Form(""),
    customer_phone: str = Form(""),
    customer_type: str = Form("Residential Client"),
    login_username: str = Form(...),
    login_password: str = Form(...),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    clean_username = login_username.strip()
    if not clean_username or not login_password:
        raise HTTPException(status_code=400, detail="Login username and password are required.")

    if db.query(Project).filter(Project.username == clean_username).first():
        raise HTTPException(status_code=400, detail="That username is already taken.")

    project = Project(
        customer_name=customer_name.strip(),
        customer_email=customer_email.strip() or None,
        customer_phone=customer_phone.strip() or None,
        customer_type=customer_type,
        is_active=1,
        username=clean_username,
        password_hash=hash_password(login_password),
    )
    db.add(project)
    db.flush()  # get project.id

    for i, name in enumerate(STAGE_TEMPLATE, start=1):
        db.add(Stage(project_id=project.id, name=name, order_index=i, status="pending"))
    for activity_type in ACTIVITY_TYPES:
        db.add(SiteActivity(project_id=project.id, activity_type=activity_type, status="pending"))

    db.commit()
    return RedirectResponse(url=f"/manager/projects/{project.id}", status_code=303)


@app.get("/manager/projects/{project_id}", response_class=HTMLResponse)
async def manager_project_detail(project_id: int, request: Request, db: Session = Depends(get_db)):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    stages = sorted(project.stages, key=lambda s: s.order_index)
    notifications = (
        db.query(Notification)
        .filter(Notification.project_id == project.id)
        .order_by(Notification.created_at.desc())
        .all()
    )

    activities_by_type = _get_activities_by_type(project)
    activities = [
        _serialize_activity(activities_by_type.get(t), db) for t in ACTIVITY_TYPES
        if activities_by_type.get(t)
    ]

    return templates.TemplateResponse(
        request=request,
        name="manager.html",
        context={
            "view": "detail",
            "project": project,
            "stages": stages,
            "notifications": notifications,
            "status_options": ["pending", "active", "completed"],
            "activities": activities,
        },
    )


@app.post("/manager/projects/{project_id}/reset-password")
async def reset_client_password(
    project_id: int,
    request: Request,
    login_password: str = Form(...),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not login_password:
        raise HTTPException(status_code=400, detail="New password cannot be empty.")

    project.password_hash = hash_password(login_password)
    db.commit()
    return RedirectResponse(url=f"/manager/projects/{project_id}", status_code=303)


@app.post("/manager/projects/{project_id}/stages/add")
async def add_stage(
    project_id: int,
    request: Request,
    name: str = Form(...),
    status: str = Form("pending"),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    max_order = db.query(Stage).filter(Stage.project_id == project_id).count()
    new_stage = Stage(
        project_id=project_id,
        name=name.strip(),
        order_index=max_order + 1,
        status=status,
    )
    if status == "active":
        _clear_other_active(db, project_id, exclude_stage_id=None)

    db.add(new_stage)
    db.commit()
    return RedirectResponse(url=f"/manager/projects/{project_id}", status_code=303)


@app.post("/manager/projects/{project_id}/stages/{stage_id}/status")
async def update_stage_status(
    project_id: int,
    stage_id: int,
    request: Request,
    status: str = Form(...),
    db: Session = Depends(get_db),
):
    """AJAX endpoint — returns JSON, no page reload on the manager side."""
    guard = _auth_guard(request, "admin")
    if guard:
        raise HTTPException(status_code=401, detail="Not authorized. Please log in again.")

    stage = db.query(Stage).filter(Stage.id == stage_id, Stage.project_id == project_id).first()
    if not stage:
        raise HTTPException(status_code=404, detail="Stage not found.")

    if status == "active":
        _clear_other_active(db, project_id, exclude_stage_id=stage_id)

    stage.status = status
    db.commit()

    # report back which other stages (if any) were auto-flipped to pending,
    # so the client-side JS can update their circles too without a reload.
    flipped = (
        db.query(Stage)
        .filter(Stage.project_id == project_id, Stage.status == "pending", Stage.id != stage_id)
        .all()
    ) if status == "active" else []

    return JSONResponse({
        "ok": True,
        "stage_id": stage.id,
        "status": stage.status,
        "flipped_to_pending": [s.id for s in flipped],
    })


@app.post("/manager/projects/{project_id}/stages/{stage_id}/rename")
async def rename_stage(
    project_id: int,
    stage_id: int,
    request: Request,
    name: str = Form(...),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    stage = db.query(Stage).filter(Stage.id == stage_id, Stage.project_id == project_id).first()
    if not stage:
        raise HTTPException(status_code=404, detail="Stage not found.")

    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Stage name cannot be empty.")

    stage.name = clean_name
    db.commit()
    return RedirectResponse(url=f"/manager/projects/{project_id}#stages_section", status_code=303)


@app.post("/manager/projects/{project_id}/stages/{stage_id}/delete")
async def delete_stage(project_id: int, stage_id: int, request: Request, db: Session = Depends(get_db)):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    stage = db.query(Stage).filter(Stage.id == stage_id, Stage.project_id == project_id).first()
    if not stage:
        raise HTTPException(status_code=404, detail="Stage not found.")

    db.delete(stage)
    db.flush()

    # keep order_index contiguous after removal
    remaining = (
        db.query(Stage)
        .filter(Stage.project_id == project_id)
        .order_by(Stage.order_index)
        .all()
    )
    for i, s in enumerate(remaining, start=1):
        s.order_index = i

    db.commit()
    return RedirectResponse(url=f"/manager/projects/{project_id}#stages_section", status_code=303)


def _clear_other_active(db: Session, project_id: int, exclude_stage_id: Optional[int]):
    """Only one stage should be 'active' at a time for the stepper to make sense."""
    q = db.query(Stage).filter(Stage.project_id == project_id, Stage.status == "active")
    if exclude_stage_id is not None:
        q = q.filter(Stage.id != exclude_stage_id)
    for s in q.all():
        s.status = "pending"


@app.post("/manager/projects/{project_id}/activities/{activity_type}/upload")
async def upload_activity_images(
    project_id: int,
    activity_type: str,
    request: Request,
    is_sketch: Optional[str] = Form(None),
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    if activity_type not in ACTIVITY_TYPES:
        raise HTTPException(status_code=404, detail="Unknown activity type.")

    activity = (
        db.query(SiteActivity)
        .filter(SiteActivity.project_id == project_id, SiteActivity.activity_type == activity_type)
        .first()
    )
    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found.")

    image_type = "sketch" if (is_sketch and activity_type == "site_survey") else "photo"

    for f in files:
        if not f.filename:
            continue
        path = _save_upload(f, project_id, activity_type)
        db.add(SiteActivityImage(activity_id=activity.id, file_path=path, image_type=image_type))

    if activity.status == "pending":
        activity.status = "submitted"

    db.commit()
    return RedirectResponse(url=f"/manager/projects/{project_id}#activities", status_code=303)


@app.post("/manager/notifications/add")
async def add_notification(
    request: Request,
    message: str = Form(...),
    project_id: Optional[str] = Form(None),  # "" or "all" => broadcast
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    target_id = None
    if project_id and project_id not in ("", "all"):
        target_id = int(project_id)

    db.add(Notification(project_id=target_id, message=message.strip()))
    db.commit()

    if target_id:
        return RedirectResponse(url=f"/manager/projects/{target_id}", status_code=303)
    return RedirectResponse(url="/manager", status_code=303)


@app.post("/manager/notifications/{notification_id}/update")
async def update_notification(
    notification_id: int,
    request: Request,
    message: str = Form(...),
    next: str = Form("/manager"),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    notif = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")

    clean_message = message.strip()
    if not clean_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    notif.message = clean_message
    db.commit()
    return RedirectResponse(url=next, status_code=303)


@app.post("/manager/notifications/{notification_id}/delete")
async def delete_notification(
    notification_id: int,
    request: Request,
    next: str = Form("/manager"),
    db: Session = Depends(get_db),
):
    guard = _auth_guard(request, "admin")
    if guard:
        return guard

    notif = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")

    db.delete(notif)
    db.commit()
    return RedirectResponse(url=next, status_code=303)