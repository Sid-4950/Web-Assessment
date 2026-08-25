import random
import re

import pytest

from app.models.attempt import Attempt
from app.models.enums import AttemptStatus
from app.services.selection import (
    InsufficientQuestionBankError,
    select_questions_for_attempt,
    start_new_attempt,
)

OPTION_ID_RE = re.compile(r'id="opt-(\d+)"')


def test_selection_is_stable_across_repeated_renders(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(question_count=8, requires_all_modules=False)
    make_bank(course, 30, topics=["A", "B", "C", "D"])

    login(user)
    client.post(f"/assessment/{course.code}/start")

    renders = []
    for _ in range(3):
        resp = client.get("/assessment/attempt/1/q/1")
        assert resp.status_code == 200
        option_ids = OPTION_ID_RE.findall(resp.get_data(as_text=True))
        renders.append(option_ids)

    assert renders[0] == renders[1] == renders[2]
    assert len(renders[0]) > 0


def test_selection_is_stable_question_order_across_positions(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(question_count=6, requires_all_modules=False)
    make_bank(course, 30, topics=["A", "B", "C", "D"])

    login(user)
    client.post(f"/assessment/{course.code}/start")

    attempt = Attempt.query.first()
    first_pass = [aq.question_id for aq in attempt.attempt_questions]

    # Refresh (simulated by a fresh query) must show the identical order.
    attempt = Attempt.query.first()
    second_pass = [aq.question_id for aq in attempt.attempt_questions]

    assert first_pass == second_pass


def test_bank_shortfall_refuses_to_start(app, make_course, make_bank):
    course = make_course(question_count=10, requires_all_modules=False)
    make_bank(course, 4, topics=["A"])

    with pytest.raises(InsufficientQuestionBankError) as exc_info:
        select_questions_for_attempt(course, random.Random(1))

    assert course.code in str(exc_info.value)
    assert "4" in str(exc_info.value)


def test_bank_shortfall_start_route_shows_admin_error_not_500(app, client, login, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(question_count=10, requires_all_modules=False)
    make_bank(course, 3, topics=["A"])

    login(user)
    resp = client.post(f"/assessment/{course.code}/start", follow_redirects=True)
    assert resp.status_code == 200  # redirected back with a flash, not a 500
    assert b"requires 10 questions" in resp.data


def test_seed_reproducibility(app, make_course, make_bank):
    course = make_course(question_count=10, requires_all_modules=False)
    make_bank(course, 50, topics=["A", "B", "C", "D"])

    seed = 123456789
    first = select_questions_for_attempt(course, random.Random(seed))
    second = select_questions_for_attempt(course, random.Random(seed))

    assert [q.id for q in first] == [q.id for q in second]


def test_selection_distribution_over_many_attempts(app, make_course, make_bank):
    course = make_course(question_count=10, requires_all_modules=False)
    bank = make_bank(course, 60, topics=["A", "B", "C", "D"])  # 15 per topic

    draw_counts = {q.id: 0 for q in bank}
    topic_draw_counts = {"A": 0, "B": 0, "C": 0, "D": 0}

    n_attempts = 200
    for i in range(n_attempts):
        selected = select_questions_for_attempt(course, random.Random(i))
        for q in selected:
            draw_counts[q.id] += 1
            topic_draw_counts[q.topic] += 1

    never_drawn = [qid for qid, count in draw_counts.items() if count == 0]
    assert not never_drawn, f"{len(never_drawn)} questions were never drawn in {n_attempts} attempts"

    total_drawn = sum(topic_draw_counts.values())
    for topic, count in topic_draw_counts.items():
        share = count / total_drawn
        # Each topic has an equal 15/60 share of the bank -> ~25% each.
        assert 0.20 <= share <= 0.30, f"topic {topic} share {share:.3f} out of tolerance"


def test_start_new_attempt_persists_snapshot(app, make_user, make_course, make_bank):
    user = make_user()
    course = make_course(question_count=5, requires_all_modules=False)
    make_bank(course, 20, topics=["A", "B"])

    attempt = start_new_attempt(user, course)
    assert attempt.status == AttemptStatus.IN_PROGRESS
    assert len(attempt.attempt_questions) == 5
    positions = [aq.position for aq in attempt.attempt_questions]
    assert positions == list(range(1, 6))
    for aq in attempt.attempt_questions:
        assert len(aq.option_order) == len(aq.question.options)
