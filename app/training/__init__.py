from flask import Blueprint

training_bp = Blueprint("training", __name__, template_folder="../templates/training")

from app.training import routes  # noqa: E402,F401
