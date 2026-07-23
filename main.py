from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import Optional

from database import get_db, engine, Base
from models import Project, Stage, Notification
from seed import seed_if_empty, STAGE_TEMPLATE

app = FastAPI()
templates = Jinja2Templates(directory="frontend")

Base.metadata.create_all(bind=engine)
seed_if_empty()


# ---------------------------------------------------------------------------
# CLIENT-FACING DASHBOARD
# ---------------------------------------------------------------------------

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_default(db: Session = Depends(get_db)):
    """Convenience redirect: send to the first active project."""
    project = db.query(Project).filter(Project.is_active == 1).order_by(Project.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="No active projects found.")
    return RedirectResponse(url=f"/dashboard/{project.id}")


@app.get("/dashboard/{project_id}", response_class=HTMLResponse)
async def get_dashboard(project_id: int, request: Request, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    stages = sorted(project.stages, key=lambda s: s.order_index)

    # Alerts: this project's own notifications + broadcast (project_id IS NULL)
    alerts = (
        db.query(Notification)
        .filter(or_(Notification.project_id == project.id, Notification.project_id.is_(None)))
        .order_by(Notification.created_at.desc())
        .all()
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
            "customer": customer_data,
            "project_stages": stage_data,
            "notifications": alert_data,
        },
    )


# ---------------------------------------------------------------------------
# MANAGER PANEL
# ---------------------------------------------------------------------------

@app.get("/manager", response_class=HTMLResponse)
async def manager_home(request: Request, db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.id).all()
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
            "total": total,
            "completed": completed,
            "percent": round((completed / total) * 100) if total else 0,
            "active_stage": active_stage,
        })

    return templates.TemplateResponse(
        request=request,
        name="manager.html",
        context={"view": "home", "projects": project_rows},
    )


@app.get("/manager/projects/{project_id}", response_class=HTMLResponse)
async def manager_project_detail(project_id: int, request: Request, db: Session = Depends(get_db)):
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

    return templates.TemplateResponse(
        request=request,
        name="manager.html",
        context={
            "view": "detail",
            "project": project,
            "stages": stages,
            "notifications": notifications,
            "status_options": ["pending", "active", "completed"],
        },
    )


@app.post("/manager/projects/{project_id}/stages/add")
async def add_stage(
    project_id: int,
    name: str = Form(...),
    status: str = Form("pending"),
    db: Session = Depends(get_db),
):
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
    status: str = Form(...),
    db: Session = Depends(get_db),
):
    stage = db.query(Stage).filter(Stage.id == stage_id, Stage.project_id == project_id).first()
    if not stage:
        raise HTTPException(status_code=404, detail="Stage not found.")

    if status == "active":
        _clear_other_active(db, project_id, exclude_stage_id=stage_id)

    stage.status = status
    db.commit()
    return RedirectResponse(url=f"/manager/projects/{project_id}", status_code=303)


def _clear_other_active(db: Session, project_id: int, exclude_stage_id: Optional[int]):
    """Only one stage should be 'active' at a time for the stepper to make sense."""
    q = db.query(Stage).filter(Stage.project_id == project_id, Stage.status == "active")
    if exclude_stage_id is not None:
        q = q.filter(Stage.id != exclude_stage_id)
    for s in q.all():
        s.status = "pending"


@app.post("/manager/notifications/add")
async def add_notification(
    message: str = Form(...),
    project_id: Optional[str] = Form(None),  # "" or "all" => broadcast
    db: Session = Depends(get_db),
):
    target_id = None
    if project_id and project_id not in ("", "all"):
        target_id = int(project_id)

    db.add(Notification(project_id=target_id, message=message.strip()))
    db.commit()

    if target_id:
        return RedirectResponse(url=f"/manager/projects/{target_id}", status_code=303)
    return RedirectResponse(url="/manager", status_code=303)