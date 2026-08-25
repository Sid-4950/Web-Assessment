"""Model package. Import all models here so Flask-Migrate autogenerate
and db.create_all() can discover every table via a single import.
"""
from app.models.enums import AttemptStatus, Difficulty, QuestionType  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.course import Course, Module, ModuleProgress  # noqa: F401
from app.models.question import Question, Option  # noqa: F401
from app.models.attempt import Attempt, AttemptQuestion, AttemptAnswer  # noqa: F401

__all__ = [
    "AttemptStatus",
    "Difficulty",
    "QuestionType",
    "User",
    "Course",
    "Module",
    "ModuleProgress",
    "Question",
    "Option",
    "Attempt",
    "AttemptQuestion",
    "AttemptAnswer",
]
