"""Question selection and shuffling for a new assessment attempt.

Everything here runs exactly once, at attempt creation. The resulting
AttemptQuestion rows (question order + option order) are the permanent
record for that attempt — nothing is ever reshuffled at render time.
A refresh, a back button, a resumed session, or a second tab all read
the same rows and therefore see an identical assessment.

Selection algorithm (see select_questions_for_attempt for the full
docstring):

  1. Load the active question bank for the course.
  2. Group by topic. Allocate course.question_count across topics in
     proportion to each topic's share of the bank, using the largest
     remainder method so the rounding is fair and the total is exact.
  3. Within each topic's quota, allocate across difficulty using the
     configured target mix (app.config["DIFFICULTY_MIX"]), again via
     largest remainder, clamped to what's actually available and with
     any shortfall redistributed to other difficulties in the same
     topic (capacity always covers this because the topic quota never
     exceeds the topic's own bank size).
  4. If, after all that, the total drawn is still short of
     question_count (only possible from pathological rounding), fill
     the gap from the remaining, not-yet-drawn pool at random.
  5. Shuffle the final question order.
  6. For each question, decide its option presentation order: shuffled
     when course.shuffle_options is set, except TRUE_FALSE questions,
     which always keep a fixed True-then-False order.

Every random choice is drawn from a single random.Random(seed) instance
so a stored seed can reproduce an attempt's exact selection later.
"""
from __future__ import annotations

import logging
import random
import secrets
from collections import defaultdict

from flask import current_app

from app.extensions import db
from app.models.attempt import Attempt, AttemptQuestion
from app.models.course import Course
from app.models.enums import AttemptStatus, Difficulty, QuestionType
from app.models.question import Question
from app.services.time_utils import utcnow

logger = logging.getLogger(__name__)


class InsufficientQuestionBankError(Exception):
    """Raised when a course's active question bank is smaller than
    course.question_count. The caller (assessment routes) must turn this
    into an administrator-facing error naming the course and shortfall —
    never silently serve a shorter assessment.
    """

    def __init__(self, course: Course, available: int):
        self.course = course
        self.available = available
        self.required = course.question_count
        super().__init__(
            f"Course '{course.code}' requires {self.required} questions but only "
            f"{available} active question(s) are available. An administrator "
            f"needs to add more questions to the bank before this assessment "
            f"can run."
        )


def _largest_remainder(weights: dict, total_target: int, rng: random.Random) -> dict:
    """Distribute an integer `total_target` across `weights.keys()` in
    proportion to their (non-negative) weights, using the largest
    remainder method. Ties in the fractional remainder are broken via a
    seeded shuffle so the result is deterministic for a given rng state
    but not biased toward key ordering.
    """
    total_weight = sum(weights.values())
    keys = list(weights.keys())
    if total_target <= 0 or total_weight <= 0:
        return {k: 0 for k in keys}

    raw = {k: total_target * weights[k] / total_weight for k in keys}
    floors = {k: int(raw[k]) for k in keys}
    remainder = total_target - sum(floors.values())

    rng.shuffle(keys)
    keys.sort(key=lambda k: raw[k] - floors[k], reverse=True)
    for k in keys[:remainder]:
        floors[k] += 1
    return floors


def _allocate_difficulty_within_topic(
    quota: int, available: dict, rng: random.Random
) -> dict:
    """Allocate a topic's quota across difficulties using the configured
    target mix, clamped to what's available, redistributing any
    shortfall to difficulties with spare capacity. Always sums to
    `quota` provided sum(available.values()) >= quota, which callers
    guarantee.
    """
    mix = current_app.config.get(
        "DIFFICULTY_MIX",
        {"EASY": 1 / 3, "MEDIUM": 1 / 3, "HARD": 1 / 3},
    )
    weights = {d: mix.get(d.value, 0) for d in available}
    if sum(weights.values()) <= 0:
        weights = {d: 1 for d in available}

    desired = _largest_remainder(weights, quota, rng)
    allocation = {d: min(desired[d], available[d]) for d in available}
    shortfall = quota - sum(allocation.values())

    if shortfall > 0:
        candidates = [d for d in available if available[d] - allocation[d] > 0]
        rng.shuffle(candidates)
        i = 0
        while shortfall > 0 and candidates:
            d = candidates[i % len(candidates)]
            if available[d] - allocation[d] > 0:
                allocation[d] += 1
                shortfall -= 1
            candidates = [d for d in candidates if available[d] - allocation[d] > 0]
            if not candidates:
                break
            i += 1

    return allocation


def select_questions_for_attempt(course: Course, rng: random.Random) -> list[Question]:
    """Draw course.question_count active questions for `course`, stratified
    by topic and weighted by difficulty. See module docstring for the
    full algorithm. Raises InsufficientQuestionBankError if the active
    bank is smaller than course.question_count.
    """
    bank = Question.query.filter_by(course_id=course.id, is_active=True).all()
    if len(bank) < course.question_count:
        raise InsufficientQuestionBankError(course, len(bank))

    by_topic: dict[str, list[Question]] = defaultdict(list)
    for q in bank:
        by_topic[q.topic].append(q)

    selected: list[Question] = []
    selected_ids: set[int] = set()

    if len(by_topic) <= 1:
        # Nothing to stratify against — fall back to a single pool,
        # still weighted by difficulty. This is the "topic is empty /
        # only one topic" fallback called out in the spec.
        logger.info(
            "selection: course %s has %d topic(s); skipping topic stratification",
            course.code,
            len(by_topic),
        )
        topic_quotas = {next(iter(by_topic), ""): course.question_count} if by_topic else {}
    else:
        topic_sizes = {topic: len(qs) for topic, qs in by_topic.items()}
        topic_quotas = _largest_remainder(topic_sizes, course.question_count, rng)

    for topic, quota in topic_quotas.items():
        if quota <= 0:
            continue
        pool = by_topic[topic]
        available = defaultdict(int)
        by_difficulty: dict[Difficulty, list[Question]] = defaultdict(list)
        for q in pool:
            by_difficulty[q.difficulty].append(q)
            available[q.difficulty] += 1

        allocation = _allocate_difficulty_within_topic(quota, available, rng)
        for difficulty, count in allocation.items():
            if count <= 0:
                continue
            candidates = by_difficulty[difficulty]
            chosen = rng.sample(candidates, min(count, len(candidates)))
            for q in chosen:
                if q.id not in selected_ids:
                    selected.append(q)
                    selected_ids.add(q.id)

    # Defensive top-up: only reachable from pathological rounding edge
    # cases, since the math above is designed to always hit the target.
    if len(selected) < course.question_count:
        remaining_pool = [q for q in bank if q.id not in selected_ids]
        shortfall = course.question_count - len(selected)
        logger.warning(
            "selection: course %s short by %d after stratified draw, "
            "filling from remaining pool at random",
            course.code,
            shortfall,
        )
        top_up = rng.sample(remaining_pool, min(shortfall, len(remaining_pool)))
        selected.extend(top_up)

    rng.shuffle(selected)
    return selected[: course.question_count]


def build_option_order(question: Question, course: Course, rng: random.Random) -> list[int]:
    """Decide the presentation order of a question's options.

    TRUE_FALSE always keeps a fixed True-then-False order regardless of
    course.shuffle_options — shuffling a two-item true/false question
    adds no security and only confuses learners.
    """
    option_ids = [o.id for o in question.options]
    if question.qtype == QuestionType.TRUE_FALSE:
        # Options are authored True first, then False (see seed.py); keep
        # that authored order rather than re-sorting by anything guessable.
        return option_ids
    if course.shuffle_options:
        shuffled = list(option_ids)
        rng.shuffle(shuffled)
        return shuffled
    return option_ids


def start_new_attempt(user, course: Course) -> Attempt:
    """Create a brand-new attempt: draw questions, decide presentation
    order, and persist the AttemptQuestion snapshot. Callers must run
    services.eligibility.check_eligibility first — this function does
    not re-check attempt limits or resume logic.
    """
    seed = secrets.randbits(32)
    rng = random.Random(seed)

    questions = select_questions_for_attempt(course, rng)

    attempt_number = (
        Attempt.query.filter_by(user_id=user.id, course_id=course.id).count() + 1
    )
    started_at = utcnow()
    expires_at = None
    if course.time_limit_minutes:
        from datetime import timedelta

        expires_at = started_at + timedelta(minutes=course.time_limit_minutes)

    attempt = Attempt(
        user_id=user.id,
        course_id=course.id,
        attempt_number=attempt_number,
        seed=seed,
        started_at=started_at,
        expires_at=expires_at,
        status=AttemptStatus.IN_PROGRESS,
        points_possible=sum(q.points for q in questions),
        points_awarded=0,
    )
    db.session.add(attempt)
    db.session.flush()  # assign attempt.id for the AttemptQuestion rows

    for position, question in enumerate(questions, start=1):
        option_order = build_option_order(question, course, rng)
        db.session.add(
            AttemptQuestion(
                attempt_id=attempt.id,
                question_id=question.id,
                position=position,
                option_order=option_order,
                points_possible=question.points,
            )
        )

    db.session.commit()
    return attempt
