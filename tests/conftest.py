import pytest

from app import create_app
from app.extensions import db as _db
from app.models.course import Course
from app.models.enums import Difficulty, QuestionType
from app.models.question import Option, Question
from app.models.user import User

DEFAULT_PASSWORD = "password123"


@pytest.fixture
def app():
    application = create_app("testing")
    with application.app_context():
        _db.create_all()
        yield application
        _db.session.remove()
        _db.drop_all()


@pytest.fixture
def db(app):
    return _db


@pytest.fixture
def make_user(db):
    counter = {"n": 0}

    def _make(email=None, full_name="Test User", password=DEFAULT_PASSWORD):
        counter["n"] += 1
        email = email or f"user{counter['n']}@example.com"
        user = User(email=email, full_name=full_name)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        return user

    return _make


@pytest.fixture
def make_course(db):
    counter = {"n": 0}

    def _make(code=None, **overrides):
        counter["n"] += 1
        code = code or f"TEST-{counter['n']}"
        fields = dict(
            title="Test Course",
            description="A test course.",
            category="General",
            estimated_minutes=10,
            is_active=True,
            question_count=5,
            pass_mark_percent=70.0,
            time_limit_minutes=None,
            max_attempts=None,
            cooldown_minutes=None,
            shuffle_options=True,
            show_answers_after_submit=True,
            requires_all_modules=False,
        )
        fields.update(overrides)
        course = Course(code=code, **fields)
        db.session.add(course)
        db.session.commit()
        return course

    return _make


@pytest.fixture
def make_question(db):
    counter = {"n": 0}

    def _make(
        course,
        topic="General",
        difficulty=Difficulty.EASY,
        qtype=QuestionType.SINGLE_CHOICE,
        n_correct=1,
        n_incorrect=3,
        text=None,
        points=1,
    ):
        counter["n"] += 1
        text = text or f"Question {counter['n']}"
        q = Question(
            course_id=course.id, topic=topic, difficulty=difficulty, qtype=qtype,
            text=text, explanation=f"Explanation for {text}", points=points,
        )
        if qtype == QuestionType.TRUE_FALSE:
            q.options.append(Option(text="True", is_correct=True))
            q.options.append(Option(text="False", is_correct=False))
        else:
            for i in range(n_correct):
                q.options.append(Option(text=f"Correct {i}", is_correct=True))
            for i in range(n_incorrect):
                q.options.append(Option(text=f"Wrong {i}", is_correct=False))
        db.session.add(q)
        db.session.commit()
        return q

    return _make


@pytest.fixture
def make_bank(make_question):
    def _make(course, count, topics=None, difficulties=None, **kwargs):
        topics = topics or ["General"]
        difficulties = difficulties or [Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD]
        qs = []
        for i in range(count):
            topic = topics[i % len(topics)]
            difficulty = difficulties[i % len(difficulties)]
            qs.append(
                make_question(
                    course, topic=topic, difficulty=difficulty,
                    text=f"{topic} Q{i}", **kwargs,
                )
            )
        return qs

    return _make


@pytest.fixture
def login(client):
    def _login(user, password=DEFAULT_PASSWORD):
        return client.post(
            "/login",
            data={"email": user.email, "password": password},
            follow_redirects=True,
        )

    return _login
