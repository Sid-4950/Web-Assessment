from flask import abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.assessment import assessment_bp
from app.assessment.forms import ConfirmSubmitForm
from app.extensions import db
from app.models.attempt import Attempt, AttemptAnswer
from app.models.course import Course
from app.models.enums import AttemptStatus
from app.services.eligibility import check_eligibility, close_if_expired
from app.services.grading import finalize_attempt
from app.services.selection import InsufficientQuestionBankError, start_new_attempt
from app.services.time_utils import utcnow


def _wants_json() -> bool:
    return (
        request.is_json
        or request.headers.get("X-Requested-With") == "fetch"
        or request.accept_mimetypes.best == "application/json"
    )


def _payload():
    if request.is_json:
        return request.get_json(silent=True) or {}
    return request.form


def _get_owned_attempt(attempt_id: int) -> Attempt:
    attempt = db.session.get(Attempt, attempt_id)
    if attempt is None:
        abort(404)
    if attempt.user_id != current_user.id:
        abort(403)
    return attempt


def _ordered_options(aq) -> list[dict]:
    """Serialise a question's options for the client: id and text only.

    Never include is_correct, explanation, or anything else that would
    leak the answer key before grading.
    """
    options_by_id = {o.id: o for o in aq.question.options}
    return [{"id": oid, "text": options_by_id[oid].text} for oid in aq.option_order]


@assessment_bp.route("/<code>/start", methods=["POST"])
@login_required
def start(code):
    course = Course.query.filter_by(code=code, is_active=True).first_or_404()
    eligibility = check_eligibility(current_user, course)

    if eligibility.resume_attempt is not None:
        return redirect(
            url_for("assessment.question_view", attempt_id=eligibility.resume_attempt.id, position=1)
        )

    if not eligibility.can_start:
        flash(eligibility.reason or "You are not eligible to start this assessment.", "warning")
        return redirect(url_for("training.overview", code=course.code))

    try:
        attempt = start_new_attempt(current_user, course)
    except InsufficientQuestionBankError as e:
        current_app.logger.error("Cannot start attempt: %s", e)
        flash(str(e), "danger")
        return redirect(url_for("training.overview", code=course.code))

    return redirect(url_for("assessment.question_view", attempt_id=attempt.id, position=1))


@assessment_bp.route("/attempt/<int:attempt_id>/q/<int:position>")
@login_required
def question_view(attempt_id, position):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)

    if attempt.status != AttemptStatus.IN_PROGRESS:
        return redirect(url_for("results.show", attempt_id=attempt.id))

    total = len(attempt.attempt_questions)
    if position < 1 or position > total:
        abort(404)

    aq = next(a for a in attempt.attempt_questions if a.position == position)
    options = _ordered_options(aq)
    selected = aq.answer.selected_option_ids if aq.answer else []

    nav = [
        {
            "position": a.position,
            "answered": bool(a.answer and a.answer.selected_option_ids),
            "flagged": a.flagged,
        }
        for a in attempt.attempt_questions
    ]

    remaining_seconds = None
    if attempt.expires_at:
        remaining_seconds = max(int((attempt.expires_at - utcnow()).total_seconds()), 0)

    return render_template(
        "assessment/question.html",
        attempt=attempt,
        course=attempt.course,
        aq=aq,
        options=options,
        selected=selected,
        position=position,
        total=total,
        nav=nav,
        remaining_seconds=remaining_seconds,
    )


@assessment_bp.route("/attempt/<int:attempt_id>/answer", methods=["POST"])
@login_required
def answer(attempt_id):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)

    if attempt.status != AttemptStatus.IN_PROGRESS:
        if _wants_json():
            return jsonify(error="attempt_closed", status=attempt.status.value), 409
        flash("This attempt is no longer in progress.", "warning")
        return redirect(url_for("results.show", attempt_id=attempt.id))

    payload = _payload()
    try:
        position = int(payload.get("position"))
    except (TypeError, ValueError):
        abort(400)

    aq = next((a for a in attempt.attempt_questions if a.position == position), None)
    if aq is None:
        abort(404)

    if hasattr(payload, "getlist"):
        raw_ids = payload.getlist("option_id")
    else:
        raw_ids = payload.get("option_ids", [])
    try:
        selected_ids = [int(x) for x in raw_ids]
    except (TypeError, ValueError):
        abort(400)

    # Reject anything not belonging to this attempt-question's option set —
    # the option ids offered at draw time are the only valid answer.
    if not set(selected_ids).issubset(set(aq.option_order)):
        if _wants_json():
            return jsonify(error="invalid_option"), 400
        abort(400)

    if aq.answer is None:
        aq.answer = AttemptAnswer(selected_option_ids=selected_ids)
        db.session.add(aq.answer)
    else:
        aq.answer.selected_option_ids = selected_ids
        aq.answer.updated_at = utcnow()

    db.session.commit()

    if _wants_json():
        return jsonify(ok=True, position=position, selected_option_ids=selected_ids)

    flash(f"Answer saved for question {position}.", "success")
    return redirect(url_for("assessment.question_view", attempt_id=attempt.id, position=position))


@assessment_bp.route("/attempt/<int:attempt_id>/flag", methods=["POST"])
@login_required
def toggle_flag(attempt_id):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)

    if attempt.status != AttemptStatus.IN_PROGRESS:
        if _wants_json():
            return jsonify(error="attempt_closed"), 409
        return redirect(url_for("results.show", attempt_id=attempt.id))

    payload = _payload()
    try:
        position = int(payload.get("position"))
    except (TypeError, ValueError):
        abort(400)

    aq = next((a for a in attempt.attempt_questions if a.position == position), None)
    if aq is None:
        abort(404)

    aq.flagged = not aq.flagged
    db.session.commit()

    if _wants_json():
        return jsonify(ok=True, flagged=aq.flagged)
    return redirect(url_for("assessment.question_view", attempt_id=attempt.id, position=position))


@assessment_bp.route("/attempt/<int:attempt_id>/review")
@login_required
def review(attempt_id):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)

    if attempt.status != AttemptStatus.IN_PROGRESS:
        return redirect(url_for("results.show", attempt_id=attempt.id))

    rows = [
        {
            "position": aq.position,
            "topic": aq.question.topic,
            "answered": bool(aq.answer and aq.answer.selected_option_ids),
            "flagged": aq.flagged,
        }
        for aq in attempt.attempt_questions
    ]
    unanswered_count = sum(1 for r in rows if not r["answered"])
    form = ConfirmSubmitForm()

    remaining_seconds = None
    if attempt.expires_at:
        remaining_seconds = max(int((attempt.expires_at - utcnow()).total_seconds()), 0)

    return render_template(
        "assessment/review.html",
        attempt=attempt,
        course=attempt.course,
        rows=rows,
        unanswered_count=unanswered_count,
        form=form,
        remaining_seconds=remaining_seconds,
    )


@assessment_bp.route("/attempt/<int:attempt_id>/submit", methods=["POST"])
@login_required
def submit(attempt_id):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)

    # Idempotent and terminal: a second submit on an already-graded
    # attempt just shows the existing result, no re-scoring.
    if attempt.status == AttemptStatus.IN_PROGRESS:
        finalize_attempt(attempt, AttemptStatus.SUBMITTED)
        db.session.commit()

    return redirect(url_for("results.show", attempt_id=attempt.id))
