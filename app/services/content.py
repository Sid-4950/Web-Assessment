"""Lesson HTML sanitisation.

Module content is authored (currently only via seed.py — see section 11,
assumption 4) and sanitised once, at write time, against an explicit
allow-list. The stored content_html is safe to render with |safe;
raw/unsanitised HTML must never reach the template layer.
"""
from __future__ import annotations

import bleach
from flask import current_app


def sanitize_html(raw_html: str) -> str:
    tags = current_app.config["ALLOWED_HTML_TAGS"]
    attrs = current_app.config["ALLOWED_HTML_ATTRS"]
    protocols = current_app.config["ALLOWED_HTML_PROTOCOLS"]
    return bleach.clean(
        raw_html,
        tags=tags,
        attributes=attrs,
        protocols=protocols,
        strip=True,
    )
