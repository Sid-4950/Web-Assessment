from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models.attempt import Attempt
from app.models.course import Course, Module, ModuleProgress
from app.models.enums import AttemptStatus
from app.services.eligibility import check_eligibility
from app.services.time_utils import utcnow
from app.training import training_bp


def _course_progress(user, course: Course) -> dict:
    active_modules = [m for m in course.modules if m.is_active]
    if not active_modules:
        return {"completed": 0, "total": 0, "percent": 0}
    module_ids = [m.id for m in active_modules]
    completed = ModuleProgress.query.filter(
        ModuleProgress.user_id == user.id,
        ModuleProgress.module_id.in_(module_ids),
        ModuleProgress.completed_at.isnot(None),
    ).count()
    percent = round(completed / len(active_modules) * 100)
    return {"completed": completed, "total": len(active_modules), "percent": percent}


def _best_result(user, course: Course) -> Attempt | None:
    return (
        Attempt.query.filter(
            Attempt.user_id == user.id,
            Attempt.course_id == course.id,
            Attempt.status.in_([AttemptStatus.SUBMITTED, AttemptStatus.EXPIRED]),
        )
        .order_by(Attempt.score_percent.desc())
        .first()
    )


@training_bp.route("/")
@login_required
def catalogue():
    courses = Course.query.filter_by(is_active=True).order_by(Course.title).all()
    cards = []
    for course in courses:
        cards.append(
            {
                "course": course,
                "progress": _course_progress(current_user, course),
                "best_result": _best_result(current_user, course),
            }
        )
    return render_template("training/catalogue.html", cards=cards)


@training_bp.route("/<code>")
@login_required
def overview(code):
    course = Course.query.filter_by(code=code, is_active=True).first_or_404()
    modules = [m for m in course.modules if m.is_active]
    module_ids = [m.id for m in modules]
    completed_ids = {
        p.module_id
        for p in ModuleProgress.query.filter(
            ModuleProgress.user_id == current_user.id,
            ModuleProgress.module_id.in_(module_ids),
        ).filter(ModuleProgress.completed_at.isnot(None))
    }
    progress = _course_progress(current_user, course)
    eligibility = check_eligibility(current_user, course)
    best_result = _best_result(current_user, course)

    return render_template(
        "training/overview.html",
        course=course,
        modules=modules,
        completed_ids=completed_ids,
        progress=progress,
        eligibility=eligibility,
        best_result=best_result,
        now=utcnow(),
    )


@training_bp.route("/<code>/module/<int:order_index>")
@login_required
def module_view(code, order_index):
    course = Course.query.filter_by(code=code, is_active=True).first_or_404()
    module = Module.query.filter_by(
        course_id=course.id, order_index=order_index, is_active=True
    ).first_or_404()

    progress = ModuleProgress.query.filter_by(
        user_id=current_user.id, module_id=module.id
    ).first()
    if progress is None:
        progress = ModuleProgress(user_id=current_user.id, module_id=module.id)
        db.session.add(progress)
        db.session.commit()

    active_modules = [m for m in course.modules if m.is_active]
    idx = next((i for i, m in enumerate(active_modules) if m.id == module.id), None)
    prev_module = active_modules[idx - 1] if idx is not None and idx > 0 else None
    next_module = (
        active_modules[idx + 1] if idx is not None and idx + 1 < len(active_modules) else None
    )

    return render_template(
        "training/module.html",
        course=course,
        module=module,
        modules=active_modules,
        progress=progress,
        prev_module=prev_module,
        next_module=next_module,
        is_last=next_module is None,
    )


@training_bp.route("/<code>/module/<int:order_index>/complete", methods=["POST"])
@login_required
def module_complete(code, order_index):
    course = Course.query.filter_by(code=code, is_active=True).first_or_404()
    module = Module.query.filter_by(
        course_id=course.id, order_index=order_index, is_active=True
    ).first_or_404()

    progress = ModuleProgress.query.filter_by(
        user_id=current_user.id, module_id=module.id
    ).first()
    if progress is None:
        progress = ModuleProgress(user_id=current_user.id, module_id=module.id)
        db.session.add(progress)
    if progress.completed_at is None:
        progress.completed_at = utcnow()
    db.session.commit()

    active_modules = [m for m in course.modules if m.is_active]
    idx = next((i for i, m in enumerate(active_modules) if m.id == module.id), None)
    if idx is not None and idx + 1 < len(active_modules):
        next_module = active_modules[idx + 1]
        return redirect(
            url_for("training.module_view", code=course.code, order_index=next_module.order_index)
        )
    flash("Course modules complete. You're ready for the assessment.", "success")
    return redirect(url_for("training.overview", code=course.code))
