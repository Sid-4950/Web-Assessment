from flask import Blueprint

info_bp = Blueprint("info", __name__, template_folder="../templates/info")

from app.info import routes  # noqa: E402,F401
