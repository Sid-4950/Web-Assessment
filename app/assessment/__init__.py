from flask import Blueprint

assessment_bp = Blueprint("assessment", __name__, template_folder="../templates/assessment")

from app.assessment import routes  # noqa: E402,F401
