from app.extensions import db
from app.models.attempt import Attempt
from app.models.enums import Difficulty, QuestionType
from app.models.question import Option, Question


def _neutral_question(db, course, topic="General"):
    """A question with option text that carries no hint of correctness,
    so a leakage test can't accidentally pass just because the fixture's
    option text happens to say 'Correct'/'Wrong'.
    """
    q = Question(
        course_id=course.id, topic=topic, difficulty=Difficulty.EASY, qtype=QuestionType.SINGLE_CHOICE,
        text="What is the capital of Freedonia?",
        explanation="Freedonia's capital is Fredonia City, per the charter.",
        points=1,
    )
    q.options.append(Option(text="Fredonia City", is_correct=True))
    q.options.append(Option(text="Sylvania", is_correct=False))
    q.options.append(Option(text="Ambrosia", is_correct=False))
    db.session.add(q)
    db.session.commit()
    return q


def test_no_answer_leakage_on_question_page(app, client, login, make_user, make_course):
    user = make_user()
    course = make_course(question_count=1, requires_all_modules=False)
    _neutral_question(db, course)

    login(user)
    client.post(f"/assessment/{course.code}/start")
    resp = client.get("/assessment/attempt/1/q/1")
    body = resp.get_data(as_text=True)

    assert resp.status_code == 200
    # The explanation (which names the correct answer) must never appear
    # before grading.
    assert "Fredonia's capital is Fredonia City" not in body
    assert "is_correct" not in body
    assert "is-correct" not in body


def test_no_answer_leakage_on_answer_endpoint(app, client, login, make_user, make_course):
    user = make_user()
    course = make_course(question_count=1, requires_all_modules=False)
    _neutral_question(db, course)

    login(user)
    client.post(f"/assessment/{course.code}/start")

    attempt = Attempt.query.first()
    aq = attempt.attempt_questions[0]
    option_id = aq.option_order[0]

    resp = client.post(
        "/assessment/attempt/1/answer",
        data={"position": 1, "option_id": str(option_id)},
        headers={"X-Requested-With": "fetch"},
    )
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "is_correct" not in body
    assert "correct" not in body.lower()


def test_ownership_enforced_on_every_attempt_route(app, client, login, make_user, make_course, make_bank):
    owner = make_user(email="owner@example.com")
    intruder = make_user(email="intruder@example.com")
    course = make_course(question_count=5, requires_all_modules=False)
    make_bank(course, 20, topics=["A", "B"])

    login(owner)
    client.post(f"/assessment/{course.code}/start")
    attempt_id = Attempt.query.first().id

    # Log out (client is session-based; log in as the intruder instead).
    client.post("/logout")
    login(intruder)

    assert client.get(f"/assessment/attempt/{attempt_id}/q/1").status_code == 403
    assert client.post(
        f"/assessment/attempt/{attempt_id}/answer", data={"position": 1, "option_id": "1"}
    ).status_code == 403
    assert client.get(f"/assessment/attempt/{attempt_id}/review").status_code == 403
    assert client.post(f"/assessment/attempt/{attempt_id}/submit").status_code == 403
    assert client.get(f"/results/attempt/{attempt_id}").status_code == 403


def test_tampering_with_foreign_option_id_rejected(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(question_count=2, requires_all_modules=False)
    make_bank(course, 10, topics=["A"])

    login(user)
    client.post(f"/assessment/{course.code}/start")

    attempt = Attempt.query.first()
    q1_options = set(attempt.attempt_questions[0].option_order)
    q2_option_not_in_q1 = next(
        oid for oid in attempt.attempt_questions[1].option_order if oid not in q1_options
    )

    resp = client.post(
        "/assessment/attempt/1/answer",
        data={"position": 1, "option_id": str(q2_option_not_in_q1)},
    )
    assert resp.status_code == 400
