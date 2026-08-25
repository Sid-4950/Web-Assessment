from __future__ import annotations

import os

from flask import Flask, render_template

from app.config import config_by_name
from app.extensions import csrf, db, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)

    config_name = config_name or os.environ.get("FLASK_CONFIG", "default")
    app.config.from_object(config_by_name[config_name])

    os.makedirs(app.instance_path, exist_ok=True)

    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        db_path = os.path.join(app.instance_path, "training.db")
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Ensure all models are registered with SQLAlchemy's metadata.
    from app import models  # noqa: F401

    from app.auth import auth_bp
    from app.training import training_bp
    from app.assessment import assessment_bp
    from app.results import results_bp, verify_bp
    from app.info import info_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(training_bp, url_prefix="/training")
    app.register_blueprint(assessment_bp, url_prefix="/assessment")
    app.register_blueprint(results_bp, url_prefix="/results")
    app.register_blueprint(verify_bp)
    app.register_blueprint(info_bp)

    from app.services.time_utils import format_local, to_local

    app.jinja_env.filters["local_time"] = format_local
    app.jinja_env.filters["to_local"] = to_local

    register_context_processors(app)
    register_template_helpers(app)

    @app.route("/")
    def index():
        from flask_login import current_user

        if current_user.is_authenticated:
            from flask import redirect, url_for

            return redirect(url_for("training.catalogue"))
        from flask import redirect, url_for

        return redirect(url_for("auth.login"))

    @app.errorhandler(400)
    def bad_request(e):
        return render_template("errors/400.html", error=e), 400

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html", error=e), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html", error=e), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template("errors/500.html", error=e), 500

    return app


def register_context_processors(app: Flask) -> None:
    """Supplies every template with the masthead/footer chrome data: app
    version and environment name for the footer, the render-time
    timestamp shown as "Data as of", and a cache-busting asset version
    helper. Mirrors the Learning Portal design system's chrome contract.
    """
    import os as _os

    from app.services.time_utils import utcnow

    @app.context_processor
    def inject_chrome_context():
        return {
            "app_version": app.config.get("APP_VERSION", "0.0.0"),
            "environment_name": app.config.get("ENVIRONMENT_NAME", "development"),
            "is_production": app.config.get("ENVIRONMENT_NAME") == "production",
            "data_freshness": utcnow(),
        }

    def asset_version(static_path: str) -> str:
        """mtime of a static file, for a cache-busting ?v= query string --
        no build-step/Flask-Assets dependency needed."""
        full_path = _os.path.join(app.static_folder, static_path)
        try:
            return str(int(_os.path.getmtime(full_path)))
        except OSError:
            return "0"

    app.jinja_env.globals["asset_version"] = asset_version


def register_template_helpers(app: Flask) -> None:
    def user_initials(full_name: str) -> str:
        """Presentation-only helper for the masthead's avatar."""
        parts = [p for p in (full_name or "").split() if p]
        if not parts:
            return "?"
        if len(parts) == 1:
            return parts[0][0].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    app.jinja_env.globals["user_initials"] = user_initials
