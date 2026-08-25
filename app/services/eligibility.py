"""Can this user start (or resume) an assessment attempt right now?

All attempt-limit and cooldown enforcement lives here, checked
server-side at every start request — never trust a disabled button.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from flask import current_app

from app.extensions import db
from app.models.attempt import Attempt
from app.models.course import Course, Module, ModuleProgress
from app.models.enums import AttemptStatus
from app.models.user import User
from app.services.grading import finalize_attempt
from app.services.time_utils import utcnow


@dataclass
class EligibilityResult:
    can_start: bool
    reason: str | None = None
    resume_attempt: Attempt | None = None
    retry_after: datetime | None = None
    attempts_used: int = 0
    attempts_remaining: int | None = None


def is_expired(attempt: Attempt, now: datetime | None = None) -> bool:
    """Whether a timed, in-progress attempt is past its grace-adjusted deadline.

    Untimed attempts (expires_at is None) never expire.
    """
    if attempt.expires_at is None:
        return False
    now = now or utcnow()
    grace: timedelta = current_app.config.get("ASSESSMENT_GRACE", timedelta(seconds=30))
    return now > attempt.expires_at + grace


def close_if_expired(attempt: Attempt) -> Attempt:
    """If an in-progress attempt has expired, grade and close it now.

    Called on every access to an attempt (question view, answer, submit,
    review, eligibility check) so an expired attempt is never left
    dangling — section 6 of the spec requires closing on access, not
    waiting for a background job.
    """
    if attempt.status == AttemptStatus.IN_PROGRESS and is_expired(attempt):
        finalize_attempt(attempt, AttemptStatus.EXPIRED)
        db.session.commit()
    return attempt


def _modules_incomplete(user: User, course: Course) -> bool:
    active_module_ids = [m.id for m in course.modules if m.is_active]
    if not active_module_ids:
        return False
    completed_ids = {
        p.module_id
        for p in ModuleProgress.query.filter(
            ModuleProgress.user_id == user.id,
            ModuleProgress.module_id.in_(active_module_ids),
            ModuleProgress.completed_at.isnot(None),
        ).all()
    }
    return not set(active_module_ids).issubset(completed_ids)


def check_eligibility(user: User, course: Course) -> EligibilityResult:
    if not course.is_active:
        return EligibilityResult(can_start=False, reason="This course is not currently active.")

    existing = (
        Attempt.query.filter_by(
            user_id=user.id, course_id=course.id, status=AttemptStatus.IN_PROGRESS
        )
        .order_by(Attempt.started_at.desc())
        .first()
    )
    if existing is not None:
        close_if_expired(existing)
        if existing.status == AttemptStatus.IN_PROGRESS:
            return EligibilityResult(can_start=True, resume_attempt=existing)
        # else it just got closed out (expired) — fall through to normal checks

    if course.requires_all_modules and _modules_incomplete(user, course):
        return EligibilityResult(
            can_start=False,
            reason="Complete all modules before starting the assessment.",
        )

    all_attempts = (
        Attempt.query.filter_by(user_id=user.id, course_id=course.id)
        .order_by(Attempt.started_at.desc())
        .all()
    )
    attempts_used = len(all_attempts)
    attempts_remaining = (
        None if course.max_attempts is None else max(course.max_attempts - attempts_used, 0)
    )

    if course.max_attempts is not None and attempts_used >= course.max_attempts:
        return EligibilityResult(
            can_start=False,
            reason=f"You have used all {course.max_attempts} attempt(s) for this course.",
            attempts_used=attempts_used,
            attempts_remaining=0,
        )

    if course.cooldown_minutes and all_attempts:
        last = all_attempts[0]
        last_close = last.submitted_at or last.started_at
        retry_after = last_close + timedelta(minutes=course.cooldown_minutes)
        if utcnow() < retry_after:
            return EligibilityResult(
                can_start=False,
                reason=f"You must wait until {retry_after.isoformat()}Z before retrying.",
                retry_after=retry_after,
                attempts_used=attempts_used,
                attempts_remaining=attempts_remaining,
            )

    return EligibilityResult(
        can_start=True,
        attempts_used=attempts_used,
        attempts_remaining=attempts_remaining,
    )
