from app.extensions import db
from app.models.attempt import AttemptAnswer
from app.models.enums import AttemptStatus
from app.services.grading import finalize_attempt
from app.services.selection import start_new_attempt


def test_valid_certificate_code_resolves(app, client, make_user, make_course, make_bank):
    user = make_user(full_name="Pat Verifier")
    course = make_course(pass_mark_percent=0.0, requires_all_modules=False, title="Verify Me Course")
    make_bank(course, 20, topics=["A", "B"])

    attempt = start_new_attempt(user, course)
    for aq in attempt.attempt_questions:
        options_by_id = {o.id: o for o in aq.question.options}
        correct_id = next(oid for oid in aq.option_order if options_by_id[oid].is_correct)
        aq.answer = AttemptAnswer(selected_option_ids=[correct_id])
    finalize_attempt(attempt, AttemptStatus.SUBMITTED)
    db.session.commit()

    assert attempt.passed is True
    code = attempt.verification_code

    resp = client.get(f"/verify/{code}")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Pat Verifier" in body
    assert "Verify Me Course" in body


def test_invalid_certificate_code_returns_clean_not_found(app, client):
    resp = client.get("/verify/does-not-exist-123")
    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    # A rendered not-found page, not an unhandled stack trace.
    assert "Traceback" not in body
    assert "not found" in body.lower() or "no certificate" in body.lower()
