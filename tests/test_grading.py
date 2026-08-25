from app.extensions import db
from app.models.attempt import Attempt, AttemptAnswer, AttemptQuestion
from app.models.enums import AttemptStatus, QuestionType
from app.services.grading import finalize_attempt, grade_answer


def _build_attempt(db, user, course, questions):
    attempt = Attempt(
        user_id=user.id, course_id=course.id, attempt_number=1, seed=1,
        status=AttemptStatus.IN_PROGRESS, points_possible=sum(q.points for q in questions),
    )
    db.session.add(attempt)
    db.session.flush()
    for i, q in enumerate(questions, start=1):
        aq = AttemptQuestion(
            attempt_id=attempt.id, question_id=q.id, position=i,
            option_order=[o.id for o in q.options], points_possible=q.points,
        )
        db.session.add(aq)
    db.session.commit()
    return attempt


def test_grade_single_choice_correct_and_incorrect(app, db, make_user, make_course, make_question):
    with app.app_context():
        user = make_user()
        course = make_course(pass_mark_percent=50.0)
        q = make_question(course, qtype=QuestionType.SINGLE_CHOICE, n_correct=1, n_incorrect=3)
        attempt = _build_attempt(db, user, course, [q])
        aq = attempt.attempt_questions[0]
        correct_id = next(o.id for o in q.options if o.is_correct)
        wrong_id = next(o.id for o in q.options if not o.is_correct)

        is_correct, points = grade_answer(aq, [correct_id])
        assert is_correct is True and points == q.points

        is_correct, points = grade_answer(aq, [wrong_id])
        assert is_correct is False and points == 0


def test_grade_true_false(app, db, make_user, make_course, make_question):
    with app.app_context():
        user = make_user()
        course = make_course(pass_mark_percent=50.0)
        q = make_question(course, qtype=QuestionType.TRUE_FALSE)
        attempt = _build_attempt(db, user, course, [q])
        aq = attempt.attempt_questions[0]
        true_id = next(o.id for o in q.options if o.is_correct)
        false_id = next(o.id for o in q.options if not o.is_correct)

        assert grade_answer(aq, [true_id]) == (True, q.points)
        assert grade_answer(aq, [false_id]) == (False, 0)


def test_grade_multi_select_all_or_nothing(app, db, make_user, make_course, make_question):
    with app.app_context():
        user = make_user()
        course = make_course(pass_mark_percent=50.0)
        q = make_question(course, qtype=QuestionType.MULTI_SELECT, n_correct=2, n_incorrect=2)
        attempt = _build_attempt(db, user, course, [q])
        aq = attempt.attempt_questions[0]
        correct_ids = [o.id for o in q.options if o.is_correct]
        wrong_ids = [o.id for o in q.options if not o.is_correct]

        # Exactly right -> full points.
        assert grade_answer(aq, correct_ids) == (True, q.points)
        # Missing one correct option -> zero (all-or-nothing).
        assert grade_answer(aq, correct_ids[:1]) == (False, 0)
        # Right options plus one wrong one -> zero.
        assert grade_answer(aq, correct_ids + wrong_ids[:1]) == (False, 0)


def test_unanswered_scores_zero(app, db, make_user, make_course, make_question):
    with app.app_context():
        user = make_user()
        course = make_course(pass_mark_percent=50.0)
        q = make_question(course, qtype=QuestionType.SINGLE_CHOICE)
        attempt = _build_attempt(db, user, course, [q])
        aq = attempt.attempt_questions[0]

        assert grade_answer(aq, []) == (False, 0)


def test_finalize_attempt_computes_percent_and_pass_boundary_exact(app, db, make_user, make_course, make_question):
    with app.app_context():
        user = make_user()
        course = make_course(pass_mark_percent=70.0)
        # 10 single-choice questions, 1 point each -> answering exactly 7
        # correctly should score exactly 70.0% and PASS (>= is inclusive).
        questions = [make_question(course, qtype=QuestionType.SINGLE_CHOICE) for _ in range(10)]
        attempt = _build_attempt(db, user, course, questions)

        for i, aq in enumerate(attempt.attempt_questions):
            q = aq.question
            if i < 7:
                selected = [o.id for o in q.options if o.is_correct]
            else:
                selected = [o.id for o in q.options if not o.is_correct][:1]
            aq.answer = AttemptAnswer(selected_option_ids=selected)
            db.session.add(aq.answer)
        db.session.commit()

        finalize_attempt(attempt, AttemptStatus.SUBMITTED)
        db.session.commit()

        assert attempt.score_percent == 70.0
        assert attempt.passed is True
        assert attempt.status == AttemptStatus.SUBMITTED
        assert attempt.points_awarded == 7
        assert attempt.verification_code is not None


def test_finalize_attempt_just_below_pass_mark_fails(app, db, make_user, make_course, make_question):
    with app.app_context():
        user = make_user()
        course = make_course(pass_mark_percent=70.0)
        questions = [make_question(course, qtype=QuestionType.SINGLE_CHOICE) for _ in range(10)]
        attempt = _build_attempt(db, user, course, questions)

        for i, aq in enumerate(attempt.attempt_questions):
            q = aq.question
            selected = (
                [o.id for o in q.options if o.is_correct] if i < 6
                else [o.id for o in q.options if not o.is_correct][:1]
            )
            aq.answer = AttemptAnswer(selected_option_ids=selected)
            db.session.add(aq.answer)
        db.session.commit()

        finalize_attempt(attempt, AttemptStatus.SUBMITTED)
        db.session.commit()

        assert attempt.score_percent == 60.0
        assert attempt.passed is False
        assert attempt.verification_code is None
