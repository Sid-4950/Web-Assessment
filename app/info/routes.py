"""Static informational pages linked from the footer (help, policies).

Content-only stubs, no business logic. Given a real route rather than a
dead `href="#"` anchor, matching the footer's own rule that a link should
go somewhere.
"""
from flask import Blueprint, abort, render_template
from flask_login import login_required

from app.info import info_bp

POLICIES = {
    "assessment": {
        "title": "Assessment Policy",
        "body": "This page is a placeholder. Replace with your organisation's "
        "actual assessment policy — how attempts, pass marks, and retakes "
        "are governed, and what happens if a mandatory assessment lapses.",
    },
    "privacy": {
        "title": "Data & Privacy",
        "body": "This page is a placeholder. Replace with your organisation's "
        "actual data handling and privacy statement for the data this "
        "portal stores: names, emails, module progress, and assessment "
        "results.",
    },
    "accessibility": {
        "title": "Accessibility Statement",
        "body": "This page is a placeholder. Replace with your organisation's "
        "actual accessibility statement and a contact route for reporting "
        "an accessibility barrier in this portal.",
    },
}


@info_bp.route("/help")
@login_required
def help_page():
    return render_template(
        "info/stub.html",
        page_heading="Help",
        body="This page is a placeholder for training-team contact details — "
        "who to reach about a specific course, a technical problem with an "
        "assessment, or a request to reset an attempt.",
        title="Help",
    )


@info_bp.route("/policies/<slug>")
@login_required
def policy(slug):
    entry = POLICIES.get(slug)
    if entry is None:
        abort(404)
    return render_template(
        "info/stub.html", page_heading=entry["title"], body=entry["body"], title=entry["title"]
    )
