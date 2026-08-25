from app.models.attempt import Attempt
from app.models.enums import AttemptStatus


def test_double_submit_is_idempotent(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(pass_mark_percent=0.0, requires_all_modules=False)
    make_bank(course, 20, topics=["A", "B"])

    login(user)
    client.post(f"/assessment/{course.code}/start")

    attempt = Attempt.query.first()
    # Answer everything correctly so there's a real, non-zero score to
    # check doesn't drift between the two submits.
    for aq in attempt.attempt_questions:
        options_by_id = {o.id: o for o in aq.question.options}
        correct_id = next(oid for oid in aq.option_order if options_by_id[oid].is_correct)
        client.post(
            "/assessment/attempt/1/answer",
            data={"position": aq.position, "option_id": str(correct_id)},
        )

    first = client.post("/assessment/attempt/1/submit", follow_redirects=True)
    assert first.status_code == 200

    attempt = Attempt.query.first()
    first_score = attempt.score_percent
    first_awarded = attempt.points_awarded
    first_code = attempt.verification_code
    first_submitted_at = attempt.submitted_at

    second = client.post("/assessment/attempt/1/submit", follow_redirects=True)
    assert second.status_code == 200

    attempt = Attempt.query.first()
    assert attempt.status == AttemptStatus.SUBMITTED
    assert attempt.score_percent == first_score
    assert attempt.points_awarded == first_awarded
    assert attempt.verification_code == first_code
    assert attempt.submitted_at == first_submitted_at
    assert Attempt.query.count() == 1  # no second attempt/result was created
