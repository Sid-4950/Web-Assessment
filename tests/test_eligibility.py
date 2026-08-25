from datetime import timedelta

from freezegun import freeze_time

from app.models.attempt import Attempt
from app.models.enums import AttemptStatus
from app.services.eligibility import check_eligibility
from app.services.grading import finalize_attempt
from app.services.selection import start_new_attempt
from app.services.time_utils import utcnow


def test_max_attempts_exhausted_blocks_start(app, db, make_user, make_course, make_bank):
    with app.app_context():
        user = make_user()
        course = make_course(max_attempts=2, requires_all_modules=False)
        make_bank(course, 20, topics=["A", "B"])

        for _ in range(2):
            attempt = start_new_attempt(user, course)
            finalize_attempt(attempt, AttemptStatus.SUBMITTED)
            db.session.commit()

        result = check_eligibility(user, course)
        assert result.can_start is False
        assert "attempt" in result.reason.lower()
        assert result.attempts_remaining == 0


def test_cooldown_blocks_then_permits(app, db, make_user, make_course, make_bank):
    with app.app_context():
        user = make_user()
        course = make_course(cooldown_minutes=30, requires_all_modules=False)
        make_bank(course, 20, topics=["A", "B"])

        with freeze_time(utcnow()) as frozen:
            attempt = start_new_attempt(user, course)
            finalize_attempt(attempt, AttemptStatus.SUBMITTED)
            db.session.commit()

            result = check_eligibility(user, course)
            assert result.can_start is False
            assert result.retry_after is not None

            frozen.tick(timedelta(minutes=29))
            result = check_eligibility(user, course)
            assert result.can_start is False

            frozen.tick(timedelta(minutes=2))  # now 31 minutes after submit
            result = check_eligibility(user, course)
            assert result.can_start is True


def test_in_progress_attempt_resumes_instead_of_duplicating(app, db, make_user, make_course, make_bank):
    with app.app_context():
        user = make_user()
        course = make_course(max_attempts=3, requires_all_modules=False)
        make_bank(course, 20, topics=["A", "B"])

        attempt = start_new_attempt(user, course)

        result = check_eligibility(user, course)
        assert result.can_start is True
        assert result.resume_attempt is not None
        assert result.resume_attempt.id == attempt.id

        # Calling eligibility again (as the start route would on a second
        # request) must not create a second attempt.
        check_eligibility(user, course)
        assert Attempt.query.filter_by(user_id=user.id, course_id=course.id).count() == 1


def test_modules_incomplete_blocks_start(app, db, make_user, make_course, make_bank):
    from app.models.course import Module

    with app.app_context():
        user = make_user()
        course = make_course(requires_all_modules=True)
        db.session.add(Module(course_id=course.id, order_index=1, title="M1", content_html="<p>hi</p>"))
        db.session.commit()
        make_bank(course, 20, topics=["A", "B"])

        result = check_eligibility(user, course)
        assert result.can_start is False
        assert "module" in result.reason.lower()
