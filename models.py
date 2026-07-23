from sqlalchemy import (
    Column, Integer, String, DateTime, ForeignKey, CheckConstraint
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from database import Base


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String, nullable=False)
    customer_email = Column(String)
    customer_phone = Column(String)
    customer_type = Column(String, default="Residential Client")
    is_active = Column(Integer, default=1)  # 1 = ongoing, 0 = archived/finished

    stages = relationship(
        "Stage", back_populates="project",
        cascade="all, delete-orphan", order_by="Stage.order_index"
    )
    notifications = relationship(
        "Notification", back_populates="project",
        cascade="all, delete-orphan"
    )


class Stage(Base):
    __tablename__ = "stages"
    __table_args__ = (
        CheckConstraint("status IN ('completed','active','pending')", name="valid_status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    name = Column(String, nullable=False)
    order_index = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="pending")

    project = relationship("Project", back_populates="stages")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    # NULL project_id => broadcast to every active project
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    message = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    project = relationship("Project", back_populates="notifications")