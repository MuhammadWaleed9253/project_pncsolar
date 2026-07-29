"""
Run once (or import and call seed_if_empty) to populate the database
with a couple of sample projects so the dashboard/manager panel have
something to show on first run.
"""
from database import SessionLocal, engine, Base
from models import Project, Stage, Notification, SiteActivity
from pnc_auth import hash_password

# The real, de-duplicated stage template for a residential solar install.
STAGE_TEMPLATE = [
    "Site Audit",
    "System Design",
    "Permitting",
    "Material Dispatch",
    "Installation",
    "Inspection",
    "Commissioning",
    "Grid Connection",
    "Handover",
]

# The three site activities every project tracks for client approval/review.
ACTIVITY_TYPES = ["site_survey", "structure", "electrical"]


def seed_if_empty():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Project).count() > 0:
            return  # already seeded

        p1 = Project(
            customer_name="Ahmed Khan",
            customer_email="ahmed.k@example.com",
            customer_phone="+92 300 1234567",
            customer_type="Residential Client",
            is_active=1,
            username="ahmed.khan",
            password_hash=hash_password("Ahmed123!"),
        )
        p2 = Project(
            customer_name="Sara Malik",
            customer_email="sara.malik@example.com",
            customer_phone="+92 321 9876543",
            customer_type="Commercial Client",
            is_active=1,
            username="sara.malik",
            password_hash=hash_password("Sara123!"),
        )
        db.add_all([p1, p2])
        db.flush()  # get ids

        for i, name in enumerate(STAGE_TEMPLATE, start=1):
            status = "pending"
            if i <= 2:
                status = "completed"
            elif i == 3:
                status = "active"
            db.add(Stage(project_id=p1.id, name=name, order_index=i, status=status))

        for i, name in enumerate(STAGE_TEMPLATE, start=1):
            status = "pending"
            if i <= 4:
                status = "completed"
            elif i == 5:
                status = "active"
            db.add(Stage(project_id=p2.id, name=name, order_index=i, status=status))

        for p in (p1, p2):
            for activity_type in ACTIVITY_TYPES:
                db.add(SiteActivity(project_id=p.id, activity_type=activity_type, status="pending"))

        db.add(Notification(project_id=p1.id, message="Permit application submitted to NEPRA / Disco."))
        db.add(Notification(project_id=p1.id, message="Site Audit completed successfully by Engineer Ali."))
        db.add(Notification(project_id=None, message="Office will be closed on Sunday for a public holiday."))

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    seed_if_empty()
    print("Database seeded.")
    print("Demo customer logins: ahmed.khan / Ahmed123!  |  sara.malik / Sara123!")
    print("Admin login: admin / PNC123Solar123")