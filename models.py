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
    is_active = Column(Integer, default=1)      # 1 = ongoing, 0 = archived
    is_completed = Column(Integer, default=0)   # client pressed "Mark Complete"
    completed_at = Column(DateTime(timezone=True), nullable=True)

    # client portal login
    username = Column(String, unique=True, nullable=True)
    password_hash = Column(String, nullable=True)

    stages = relationship(
        "Stage", back_populates="project",
        cascade="all, delete-orphan", order_by="Stage.order_index"
    )
    notifications = relationship(
        "Notification", back_populates="project",
        cascade="all, delete-orphan"
    )
    site_activities = relationship(
        "SiteActivity", back_populates="project",
        cascade="all, delete-orphan"
    )
    reviews = relationship(
        "Review", back_populates="project",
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


class SiteActivity(Base):
    """
    One of exactly three real-world site activities per project:
    'site_survey' (view only), 'structure' (needs client approval),
    'electrical' (needs client approval).
    """
    __tablename__ = "site_activities"
    __table_args__ = (
        CheckConstraint("activity_type IN ('site_survey','structure','electrical')", name="valid_activity_type"),
        CheckConstraint("status IN ('pending','submitted','approved')", name="valid_activity_status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    activity_type = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    approved_at = Column(DateTime(timezone=True), nullable=True)

    project = relationship("Project", back_populates="site_activities")
    images = relationship(
        "SiteActivityImage", back_populates="activity",
        cascade="all, delete-orphan", order_by="SiteActivityImage.uploaded_at"
    )
    reviews = relationship(
        "Review", back_populates="activity",
        cascade="all, delete-orphan"
    )


class SiteActivityImage(Base):
    __tablename__ = "site_activity_images"
    __table_args__ = (
        CheckConstraint("image_type IN ('photo','sketch')", name="valid_image_type"),
    )

    id = Column(Integer, primary_key=True, index=True)
    activity_id = Column(Integer, ForeignKey("site_activities.id"), nullable=False)
    file_path = Column(String, nullable=False)   # web-servable path, e.g. /static/uploads/...
    image_type = Column(String, nullable=False, default="photo")
    caption = Column(String, nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())

    activity = relationship("SiteActivity", back_populates="images")


class Review(Base):
    """
    review_type = 'activity' -> tied to a specific SiteActivity (structure/electrical)
    review_type = 'overall'  -> the final experience review after project completion
    """
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("review_type IN ('activity','overall')", name="valid_review_type"),
        CheckConstraint("rating >= 1 AND rating <= 5", name="valid_rating"),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    activity_id = Column(Integer, ForeignKey("site_activities.id"), nullable=True)
    review_type = Column(String, nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    project = relationship("Project", back_populates="reviews")
    activity = relationship("SiteActivity", back_populates="reviews")