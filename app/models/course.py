from __future__ import annotations

from datetime import datetime, timezone

from app.extensions import db


class Course(db.Model):
    __tablename__ = "courses"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    category = db.Column(db.String(100), nullable=False, default="General")
    estimated_minutes = db.Column(db.Integer, nullable=False, default=30)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    # --- Assessment configuration ---
    question_count = db.Column(db.Integer, nullable=False, default=10)
    pass_mark_percent = db.Column(db.Float, nullable=False, default=70.0)
    time_limit_minutes = db.Column(db.Integer, nullable=True)  # None = untimed
    max_attempts = db.Column(db.Integer, nullable=True)  # None = unlimited
    cooldown_minutes = db.Column(db.Integer, nullable=True)  # None = no cooldown
    shuffle_options = db.Column(db.Boolean, nullable=False, default=True)
    show_answers_after_submit = db.Column(db.Boolean, nullable=False, default=True)
    requires_all_modules = db.Column(db.Boolean, nullable=False, default=True)

    modules = db.relationship(
        "Module",
        back_populates="course",
        order_by="Module.order_index",
        cascade="all, delete-orphan",
    )
    questions = db.relationship(
        "Question", back_populates="course", cascade="all, delete-orphan"
    )
    attempts = db.relationship(
        "Attempt", back_populates="course", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Course {self.code}>"


class Module(db.Model):
    __tablename__ = "modules"
    __table_args__ = (
        db.UniqueConstraint("course_id", "order_index", name="uq_module_course_order"),
    )

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False)
    order_index = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    content_html = db.Column(db.Text, nullable=False, default="")
    estimated_minutes = db.Column(db.Integer, nullable=False, default=5)
    resource_url = db.Column(db.String(500), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    course = db.relationship("Course", back_populates="modules")
    progress_records = db.relationship(
        "ModuleProgress", back_populates="module", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Module {self.course_id}:{self.order_index} {self.title!r}>"


class ModuleProgress(db.Model):
    __tablename__ = "module_progress"
    __table_args__ = (
        db.UniqueConstraint("user_id", "module_id", name="uq_progress_user_module"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    module_id = db.Column(db.Integer, db.ForeignKey("modules.id"), nullable=False)
    first_viewed_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    completed_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", back_populates="module_progress")
    module = db.relationship("Module", back_populates="progress_records")
