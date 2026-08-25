from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models.attempt import Attempt
from app.models.enums import AttemptStatus
from app.results import results_bp, verify_bp
from app.services.eligibility import check_eligibility, close_if_expired
from app.services.grading import topic_breakdown


def _get_owned_attempt(attempt_id: int) -> Attempt:
    attempt = db.session.get(Attempt, attempt_id)
    if attempt is None:
        abort(404)
    if attempt.user_id != current_user.id:
        abort(403)
    return attempt


def _build_question_rows(attempt: Attempt, reveal_answers: bool) -> list[dict]:
    rows = []
    for aq in attempt.attempt_questions:
        question = aq.question
        options_by_id = {o.id: o for o in question.options}
        selected_ids = aq.answer.selected_option_ids if aq.answer else []

        options = []
        for oid in aq.option_order:
            opt = options_by_id[oid]
            entry = {"id": oid, "text": opt.text, "was_selected": oid in selected_ids}
            if reveal_answers:
                entry["is_correct_option"] = opt.is_correct
            options.append(entry)

        rows.append(
            {
                "position": aq.position,
                "topic": question.topic,
                "text": question.text,
                "options": options,
                "is_correct": aq.answer.is_correct if aq.answer else False,
                "points_awarded": aq.answer.points_awarded if aq.answer else 0,
                "points_possible": aq.points_possible,
                "explanation": question.explanation if reveal_answers else None,
                "answered": bool(selected_ids),
            }
        )
    return rows


@results_bp.route("/attempt/<int:attempt_id>")
@login_required
def show(attempt_id):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)
    if attempt.status == AttemptStatus.IN_PROGRESS:
        flash("This assessment hasn't been submitted yet.", "info")
        return redirect(url_for("assessment.question_view", attempt_id=attempt.id, position=1))

    reveal = attempt.course.show_answers_after_submit
    rows = _build_question_rows(attempt, reveal)
    topics = topic_breakdown(attempt)
    time_taken = None
    if attempt.submitted_at and attempt.started_at:
        time_taken = attempt.submitted_at - attempt.started_at

    eligibility = check_eligibility(current_user, attempt.course)

    return render_template(
        "results/show.html",
        attempt=attempt,
        course=attempt.course,
        rows=rows,
        topics=topics,
        reveal=reveal,
        time_taken=time_taken,
        eligibility=eligibility,
    )


@results_bp.route("/attempt/<int:attempt_id>/print")
@login_required
def print_view(attempt_id):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)
    if attempt.status == AttemptStatus.IN_PROGRESS:
        flash("This assessment hasn't been submitted yet.", "info")
        return redirect(url_for("assessment.question_view", attempt_id=attempt.id, position=1))

    reveal = attempt.course.show_answers_after_submit
    rows = _build_question_rows(attempt, reveal)
    topics = topic_breakdown(attempt)
    time_taken = None
    if attempt.submitted_at and attempt.started_at:
        time_taken = attempt.submitted_at - attempt.started_at

    return render_template(
        "results/print.html",
        attempt=attempt,
        course=attempt.course,
        rows=rows,
        topics=topics,
        reveal=reveal,
        time_taken=time_taken,
        learner=current_user,
    )


@results_bp.route("/attempt/<int:attempt_id>/certificate")
@login_required
def certificate(attempt_id):
    attempt = _get_owned_attempt(attempt_id)
    close_if_expired(attempt)
    if not attempt.passed or not attempt.verification_code:
        flash("No certificate is available for this attempt.", "warning")
        return redirect(url_for("results.show", attempt_id=attempt.id))

    return render_template(
        "results/certificate.html",
        attempt=attempt,
        course=attempt.course,
        learner=current_user,
    )


@verify_bp.route("/verify/<code>")
def verify(code):
    attempt = Attempt.query.filter_by(verification_code=code).first()
    if attempt is None:
        return render_template("results/verify.html", found=False, code=code), 404
    return render_template(
        "results/verify.html",
        found=True,
        code=code,
        attempt=attempt,
        course=attempt.course,
        learner=attempt.user,
    )
