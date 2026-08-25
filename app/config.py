"""Application configuration.

Config is read from environment variables (via python-dotenv in development).
No secrets are hard-coded here.
"""
from __future__ import annotations

import os
from datetime import timedelta

from sqlalchemy.pool import StaticPool


def _bool_env(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base config. Subclassed per environment."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key-change-me")

    # Footer chrome (see app/__init__.py's register_context_processors).
    APP_VERSION = os.environ.get("APP_VERSION", "1.0.0")
    ENVIRONMENT_NAME = os.environ.get("ENVIRONMENT_NAME", "development")

    # None here means "not explicitly set"; create_app() fills in a
    # default that points at the Flask instance folder (a relative
    # sqlite:/// URI is resolved against the package root, not the
    # instance path, so we build it explicitly instead).
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    WTF_CSRF_ENABLED = True

    # Server local time for rendering (see app/services/time_utils.py).
    # All storage is UTC; this only controls display.
    DISPLAY_TIMEZONE = os.environ.get("DISPLAY_TIMEZONE", "UTC")

    # Grace window applied to server-side timer comparisons, to absorb
    # clock skew and in-flight requests. See section 6 of the spec.
    ASSESSMENT_GRACE = timedelta(seconds=30)

    # Multi-select partial credit is a policy decision, not a default.
    # Keep this off unless explicitly asked to change grading policy.
    MULTI_SELECT_PARTIAL_CREDIT = False

    # Target difficulty mix within each topic when drawing a question set.
    # Used by app/services/selection.py. Must sum to 1.0.
    DIFFICULTY_MIX = {"EASY": 0.3, "MEDIUM": 0.4, "HARD": 0.3}

    # Server-side PDF certificates. Left off — see README and section 8.
    # weasyprint requires system Pango/Cairo/GDK-PixBuf libraries.
    PDF_ENABLED = _bool_env("PDF_ENABLED", False)

    # Allow-list for sanitising module lesson content (bleach).
    ALLOWED_HTML_TAGS = [
        "p", "br", "hr",
        "h2", "h3", "h4",
        "strong", "em", "b", "i", "u",
        "ul", "ol", "li",
        "blockquote", "code", "pre",
        "a", "table", "thead", "tbody", "tr", "th", "td",
        "img",
    ]
    ALLOWED_HTML_ATTRS = {
        "a": ["href", "title", "rel", "target"],
        "img": ["src", "alt", "width", "height"],
        "table": ["class"],
        "th": ["scope"],
    }
    ALLOWED_HTML_PROTOCOLS = ["http", "https", "mailto"]


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    # StaticPool + a shared connection keeps the same in-memory database
    # visible across the multiple connections Flask-SQLAlchemy opens
    # during a test (each request otherwise gets a fresh :memory: db).
    SQLALCHEMY_ENGINE_OPTIONS = {
        "poolclass": StaticPool,
        "connect_args": {"check_same_thread": False},
    }
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "testing-secret-key"
    ENVIRONMENT_NAME = "testing"


class ProductionConfig(Config):
    DEBUG = False
    ENVIRONMENT_NAME = "production"


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}
