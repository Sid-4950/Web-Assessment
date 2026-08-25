from flask import Blueprint

results_bp = Blueprint("results", __name__, template_folder="../templates/results")
# Separate, unprefixed blueprint so /verify/<code> is a top-level public
# route rather than living under /results.
verify_bp = Blueprint("verify", __name__, template_folder="../templates/results")

from app.results import routes  # noqa: E402,F401
