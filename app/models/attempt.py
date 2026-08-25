from __future__ import annotations

from datetime import datetime, timezone

from app.extensions import db
from app.models.enums import AttemptStatus


class Attempt(db.Model):
    __tablename__ = "attempts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False)
    attempt_number = db.Column(db.Integer, nullable=False)
    # secrets.randbits(32) can exceed a 32-bit signed range -> BigInteger.
    seed = db.Column(db.BigInteger, nullable=False)
    started_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    expires_at = db.Column(db.DateTime, nullable=True)
    submitted_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(
        db.Enum(AttemptStatus, name="attempt_status_enum"),
        nullable=False,
        default=AttemptStatus.IN_PROGRESS,
    )
    points_possible = db.Column(db.Integer, nullable=False, default=0)
    points_awarded = db.Column(db.Integer, nullable=False, default=0)
    score_percent = db.Column(db.Float, nullable=True)
    passed = db.Column(db.Boolean, nullable=True)
    verification_code = db.Column(db.String(24), unique=True, nullable=True, index=True)

    user = db.relationship("User", back_populates="attempts")
    course = db.relationship("Course", back_populates="attempts")
    attempt_questions = db.relationship(
        "AttemptQuestion",
        back_populates="attempt",
        cascade="all, delete-orphan",
        order_by="AttemptQuestion.position",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Attempt {self.id} user={self.user_id} course={self.course_id} status={self.status}>"


class AttemptQuestion(db.Model):
    """The frozen snapshot of one question's presentation within an attempt.

    Written once at attempt creation (see services/selection.py) so that
    every subsequent render of this attempt is stable: same questions,
    same order, same option order, regardless of refresh, back button,
    resumed session, or second tab.
    """

    __tablename__ = "attempt_questions"
    __table_args__ = (
        db.UniqueConstraint("attempt_id", "position", name="uq_aq_attempt_position"),
        db.UniqueConstraint("attempt_id", "question_id", name="uq_aq_attempt_question"),
    )

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey("attempts.id"), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey("questions.id"), nullable=False)
    position = db.Column(db.Integer, nullable=False)
    option_order = db.Column(db.JSON, nullable=False)  # list[int] of option ids
    points_possible = db.Column(db.Integer, nullable=False)
    flagged = db.Column(db.Boolean, nullable=False, default=False)

    attempt = db.relationship("Attempt", back_populates="attempt_questions")
    question = db.relationship("Question")
    answer = db.relationship(
        "AttemptAnswer",
        back_populates="attempt_question",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<AttemptQuestion attempt={self.attempt_id} pos={self.position}>"


class AttemptAnswer(db.Model):
    __tablename__ = "attempt_answers"

    id = db.Column(db.Integer, primary_key=True)
    attempt_question_id = db.Column(
        db.Integer,
        db.ForeignKey("attempt_questions.id"),
        nullable=False,
        unique=True,
    )
    selected_option_ids = db.Column(db.JSON, nullable=False, default=list)
    is_correct = db.Column(db.Boolean, nullable=True)
    points_awarded = db.Column(db.Integer, nullable=True)
    answered_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    attempt_question = db.relationship("AttemptQuestion", back_populates="answer")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<AttemptAnswer aq={self.attempt_question_id}>"
