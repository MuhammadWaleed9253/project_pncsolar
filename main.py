from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse

app = FastAPI()
templates = Jinja2Templates(directory="frontend")

@app.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(request: Request):
    customer_data = {
        "name": "Ahmed Khan",
        "type": "Residential Client",
        "email": "ahmed.k@example.com",
        "phone": "+92 300 1234567"
    }

    stages = [
        {"name": "Site Audit", "status": "completed"},
        {"name": "System Design", "status": "completed"},
        {"name": "Permitting", "status": "active"},
        {"name": "Material Dispatch", "status": "pending"},
        {"name": "Installation", "status": "pending"},
        {"name": "Commissioning", "status": "pending"},
        {"name": "Handover", "status": "pending"},
        {"name": "Installation", "status": "pending"},
        {"name": "Commissioning", "status": "pending"},
        {"name": "Handover", "status": "pending"},
        {"name": "Installation", "status": "pending"},
        {"name": "Commissioning", "status": "pending"},
        {"name": "Handover", "status": "pending"},
        {"name": "Installation", "status": "pending"},
        {"name": "Commissioning", "status": "pending"},
        {"name": "Handover", "status": "pending"},
        {"name": "Handover", "status": "pending"},
        {"name": "Installation", "status": "pending"},
        {"name": "Commissioning", "status": "pending"},
        {"name": "Handover", "status": "pending"},
        {"name": "Handover", "status": "pending"},
        {"name": "Installation", "status": "pending"},
        {"name": "Commissioning", "status": "pending"},
        {"name": "Handover", "status": "pending"}
        
    ]

    alerts = [
        {"message": "Permit application submitted to NEPRA / Disco.", "timestamp": "Today, 10:30 AM"},
        {"message": "Site Audit completed successfully by Engineer Ali.", "timestamp": "Yesterday"},
        {"message": "Initial advance payment received.", "timestamp": "3 days ago"}
    ]

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "customer": customer_data,
            "project_stages": stages,
            "notifications": alerts
        }
    )