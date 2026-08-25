"""Server-side grading.

All scoring arithmetic lives here — never in a view function or a
template. The client only ever submits option ids; correctness is
always read back from the database.
"""
from __future__ import annotations

import secrets

from flask import current_app

from app.extensions import db
from app.models.attempt import Attempt, AttemptAnswer, AttemptQuestion
from app.models.enums import AttemptStatus, QuestionType
from app.models.question import Option
from app.services.time_utils import utcnow


def _correct_option_ids(question) -> set[int]:
    return {o.id for o in question.options if o.is_correct}


def grade_answer(attempt_question: AttemptQuestion, selected_option_ids: list[int]) -> tuple[bool, int]:
    """Grade a single answered (or unanswered) question.

    Returns (is_correct, points_awarded). Unanswered (empty selection)
    always scores zero. This is pure with respect to the database aside
    from reading the question/options already loaded on the relationship.
    """
    question = attempt_question.question
    points_possible = attempt_question.points_possible
    correct_ids = _correct_option_ids(question)
    selected = set(selected_option_ids or [])

    if not selected:
        return False, 0

    if question.qtype in (QuestionType.SINGLE_CHOICE, QuestionType.TRUE_FALSE):
        is_correct = selected == correct_ids
        return is_correct, (points_possible if is_correct else 0)

    if question.qtype == QuestionType.MULTI_SELECT:
        partial_credit = current_app.config.get("MULTI_SELECT_PARTIAL_CREDIT", False)
        if not partial_credit:
            is_correct = selected == correct_ids
            return is_correct, (points_possible if is_correct else 0)

        # Placeholder proportional formula, only reachable if explicitly
        # enabled in config. Not the default — see section 6 of the spec.
        correct_selected = len(selected & correct_ids)
        incorrect_selected = len(selected - correct_ids)
        raw = (correct_selected - incorrect_selected) / max(len(correct_ids), 1)
        raw = max(0.0, raw)
        points = round(raw * points_possible)
        is_correct = selected == correct_ids
        return is_correct, points

    raise ValueError(f"Unknown question type: {question.qtype}")  # pragma: no cover


def _generate_verification_code() -> str:
    while True:
        code = secrets.token_urlsafe(9)[:12]
        if not Attempt.query.filter_by(verification_code=code).first():
            return code


def finalize_attempt(attempt: Attempt, status: AttemptStatus) -> Attempt:
    """Grade every question in the attempt and close it out.

    Idempotent-safe by construction: callers must check attempt.status is
    still IN_PROGRESS before calling this (see services/eligibility.py and
    the submit route), so this never re-grades a terminal attempt.
    """
    points_possible = 0

    for aq in attempt.attempt_questions:
        points_possible += aq.points_possible
        answer = aq.answer
        selected = answer.selected_option_ids if answer else []
        is_correct, points = grade_answer(aq, selected)

        if answer is None:
            answer = AttemptAnswer(selected_option_ids=[])
            aq.answer = answer  # sets attempt_question_id via the relationship
            db.session.add(answer)

        answer.is_correct = is_correct
        answer.points_awarded = points

    points_awarded = sum((aq.answer.points_awarded or 0) for aq in attempt.attempt_questions)

    attempt.points_possible = points_possible
    attempt.points_awarded = points_awarded
    attempt.score_percent = (
        round(points_awarded / points_possible * 100, 1) if points_possible else 0.0
    )
    attempt.passed = attempt.score_percent >= attempt.course.pass_mark_percent
    attempt.status = status
    if attempt.submitted_at is None:
        attempt.submitted_at = utcnow()

    if attempt.passed and not attempt.verification_code:
        attempt.verification_code = _generate_verification_code()

    return attempt


def topic_breakdown(attempt: Attempt) -> list[dict]:
    """Per-topic score breakdown for the result page.

    Returns a list of dicts sorted by topic name, each with points
    possible/awarded and a percentage, for a graded (non-IN_PROGRESS)
    attempt.
    """
    by_topic: dict[str, dict] = {}
    for aq in attempt.attempt_questions:
        topic = aq.question.topic
        bucket = by_topic.setdefault(topic, {"topic": topic, "possible": 0, "awarded": 0})
        bucket["possible"] += aq.points_possible
        bucket["awarded"] += aq.answer.points_awarded if aq.answer and aq.answer.points_awarded else 0

    result = []
    for topic in sorted(by_topic):
        bucket = by_topic[topic]
        percent = round(bucket["awarded"] / bucket["possible"] * 100, 1) if bucket["possible"] else 0.0
        result.append({**bucket, "percent": percent})
    return result
