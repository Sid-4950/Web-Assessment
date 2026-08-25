from __future__ import annotations

from datetime import datetime, timezone

from app.extensions import db
from app.models.enums import Difficulty, QuestionType


class Question(db.Model):
    __tablename__ = "questions"

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False)
    topic = db.Column(db.String(120), nullable=False, index=True)
    difficulty = db.Column(
        db.Enum(Difficulty, name="difficulty_enum"), nullable=False
    )
    qtype = db.Column(
        db.Enum(QuestionType, name="question_type_enum"), nullable=False
    )
    text = db.Column(db.Text, nullable=False)
    explanation = db.Column(db.Text, nullable=False, default="")
    points = db.Column(db.Integer, nullable=False, default=1)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    course = db.relationship("Course", back_populates="questions")
    options = db.relationship(
        "Option",
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="Option.id",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Question {self.id} {self.topic}/{self.difficulty}>"


class Option(db.Model):
    __tablename__ = "options"

    id = db.Column(db.Integer, primary_key=True)
    question_id = db.Column(db.Integer, db.ForeignKey("questions.id"), nullable=False)
    text = db.Column(db.Text, nullable=False)
    is_correct = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    question = db.relationship("Question", back_populates="options")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Option {self.id} correct={self.is_correct}>"
