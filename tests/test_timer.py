from datetime import timedelta

from freezegun import freeze_time

from app.models.attempt import Attempt
from app.models.enums import AttemptStatus
from app.services.time_utils import utcnow


def test_answering_after_expiry_is_rejected(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(time_limit_minutes=10, requires_all_modules=False)
    make_bank(course, 20, topics=["A", "B"])

    with freeze_time(utcnow()) as frozen:
        login(user)
        client.post(f"/assessment/{course.code}/start")
        attempt = Attempt.query.first()
        option_id = attempt.attempt_questions[0].option_order[0]

        frozen.tick(timedelta(minutes=11))  # well past 10 min + 30s grace

        resp = client.post(
            "/assessment/attempt/1/answer",
            data={"position": 1, "option_id": str(option_id)},
            headers={"X-Requested-With": "fetch"},
        )
        assert resp.status_code == 409

        attempt = Attempt.query.first()
        assert attempt.status == AttemptStatus.EXPIRED


def test_submitting_after_expiry_grades_as_expired(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(time_limit_minutes=5, requires_all_modules=False)
    make_bank(course, 20, topics=["A", "B"])

    with freeze_time(utcnow()) as frozen:
        login(user)
        client.post(f"/assessment/{course.code}/start")

        frozen.tick(timedelta(minutes=6))
        resp = client.post("/assessment/attempt/1/submit", follow_redirects=True)
        assert resp.status_code == 200

        attempt = Attempt.query.first()
        assert attempt.status == AttemptStatus.EXPIRED
        assert attempt.submitted_at is not None
        assert attempt.score_percent is not None  # graded on whatever was answered


def test_grace_window_allows_a_short_overrun(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(time_limit_minutes=10, requires_all_modules=False)
    make_bank(course, 20, topics=["A", "B"])

    with freeze_time(utcnow()) as frozen:
        login(user)
        client.post(f"/assessment/{course.code}/start")
        attempt = Attempt.query.first()
        option_id = attempt.attempt_questions[0].option_order[0]

        # 10 seconds past the nominal deadline, inside the 30s grace window.
        frozen.tick(timedelta(minutes=10, seconds=10))
        resp = client.post(
            "/assessment/attempt/1/answer",
            data={"position": 1, "option_id": str(option_id)},
            headers={"X-Requested-With": "fetch"},
        )
        assert resp.status_code == 200

        attempt = Attempt.query.first()
        assert attempt.status == AttemptStatus.IN_PROGRESS


def test_untimed_course_never_expires(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(time_limit_minutes=None, requires_all_modules=False)
    make_bank(course, 20, topics=["A", "B"])

    with freeze_time(utcnow()) as frozen:
        login(user)
        client.post(f"/assessment/{course.code}/start")
        attempt = Attempt.query.first()
        assert attempt.expires_at is None
        option_id = attempt.attempt_questions[0].option_order[0]

        frozen.tick(timedelta(days=10))
        resp = client.post(
            "/assessment/attempt/1/answer",
            data={"position": 1, "option_id": str(option_id)},
            headers={"X-Requested-With": "fetch"},
        )
        assert resp.status_code == 200

        attempt = Attempt.query.first()
        assert attempt.status == AttemptStatus.IN_PROGRESS
