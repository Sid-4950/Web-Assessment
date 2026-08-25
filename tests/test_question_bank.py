import pytest

from app.models.enums import Difficulty, QuestionType
from app.models.question import Option, Question
from app.services.question_bank import InvalidQuestionError, validate_question


def _question(course, qtype, option_specs):
    q = Question(course_id=course.id, topic="T", difficulty=Difficulty.EASY, qtype=qtype, text="Q", explanation="E")
    for text, is_correct in option_specs:
        q.options.append(Option(text=text, is_correct=is_correct))
    return q


def test_single_choice_requires_exactly_one_correct(app, make_course):
    with app.app_context():
        course = make_course()

        ok = _question(course, QuestionType.SINGLE_CHOICE, [("A", True), ("B", False)])
        validate_question(ok)  # does not raise

        no_correct = _question(course, QuestionType.SINGLE_CHOICE, [("A", False), ("B", False)])
        with pytest.raises(InvalidQuestionError):
            validate_question(no_correct)

        two_correct = _question(course, QuestionType.SINGLE_CHOICE, [("A", True), ("B", True)])
        with pytest.raises(InvalidQuestionError):
            validate_question(two_correct)


def test_true_false_requires_exactly_one_correct_of_two_options(app, make_course):
    with app.app_context():
        course = make_course()

        ok = _question(course, QuestionType.TRUE_FALSE, [("True", True), ("False", False)])
        validate_question(ok)

        both_correct = _question(course, QuestionType.TRUE_FALSE, [("True", True), ("False", True)])
        with pytest.raises(InvalidQuestionError):
            validate_question(both_correct)

        three_options = _question(
            course, QuestionType.TRUE_FALSE, [("True", True), ("False", False), ("Maybe", False)]
        )
        with pytest.raises(InvalidQuestionError):
            validate_question(three_options)


def test_multi_select_requires_at_least_two_correct_and_one_incorrect(app, make_course):
    with app.app_context():
        course = make_course()

        ok = _question(
            course, QuestionType.MULTI_SELECT, [("A", True), ("B", True), ("C", False)]
        )
        validate_question(ok)

        only_one_correct = _question(
            course, QuestionType.MULTI_SELECT, [("A", True), ("B", False), ("C", False)]
        )
        with pytest.raises(InvalidQuestionError):
            validate_question(only_one_correct)

        no_incorrect = _question(course, QuestionType.MULTI_SELECT, [("A", True), ("B", True)])
        with pytest.raises(InvalidQuestionError):
            validate_question(no_incorrect)
