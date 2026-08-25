"""Write-time validation for the question bank.

A malformed question (wrong number of correct options) silently corrupts
every attempt that later draws it — there is no way to grade it sanely.
Call validate_question before committing any Question, including in
seed.py.
"""
from __future__ import annotations

from app.models.enums import QuestionType
from app.models.question import Question


class InvalidQuestionError(ValueError):
    pass


def validate_question(question: Question) -> None:
    correct = [o for o in question.options if o.is_correct]
    incorrect = [o for o in question.options if not o.is_correct]

    if question.qtype in (QuestionType.SINGLE_CHOICE, QuestionType.TRUE_FALSE):
        if len(correct) != 1:
            raise InvalidQuestionError(
                f"{question.qtype.value} question must have exactly one correct "
                f"option, found {len(correct)} (question: {question.text[:60]!r})"
            )
    elif question.qtype == QuestionType.MULTI_SELECT:
        if len(correct) < 2:
            raise InvalidQuestionError(
                f"MULTI_SELECT question must have at least two correct options, "
                f"found {len(correct)} (question: {question.text[:60]!r})"
            )
        if len(incorrect) < 1:
            raise InvalidQuestionError(
                f"MULTI_SELECT question must have at least one incorrect option "
                f"(question: {question.text[:60]!r})"
            )
    else:  # pragma: no cover - guarded by the enum, defensive only
        raise InvalidQuestionError(f"Unknown question type: {question.qtype}")

    if question.qtype == QuestionType.TRUE_FALSE and len(question.options) != 2:
        raise InvalidQuestionError(
            f"TRUE_FALSE question must have exactly two options, found "
            f"{len(question.options)} (question: {question.text[:60]!r})"
        )
