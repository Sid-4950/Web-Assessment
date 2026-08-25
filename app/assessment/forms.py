from flask_wtf import FlaskForm
from wtforms import SubmitField


class ConfirmSubmitForm(FlaskForm):
    """Empty except for CSRF + submit — the review page's final confirmation."""

    submit = SubmitField("Submit assessment")
