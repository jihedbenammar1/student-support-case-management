import re

from sqlalchemy import select

from app import create_app, init_db
from app.extensions import db, limiter
from app.models import User
from app.security import safe_redirect_target

VALID_PASSWORD = "Student-pass-1!"


def _csrf(client, path):
    page = client.get(path)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    if match is None:
        match = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', html)
    assert match is not None
    return match.group(1)


def _post(client, path, data, token_path=None):
    payload = dict(data)
    payload["csrf_token"] = _csrf(client, token_path or path)
    return client.post(path, data=payload)


def _register(client, **overrides):
    data = {
        "name": "Ada Student",
        "email": "ada@uni.ac.uk",
        "course": "Computing",
        "password": VALID_PASSWORD,
        "confirm_password": VALID_PASSWORD,
    }
    data.update(overrides)
    return _post(client, "/register", data)


def _login(client, email="ada@uni.ac.uk", password=VALID_PASSWORD, **extra):
    return _post(client, "/login", {"email": email, "password": password, **extra})


def _create_user(app, external_id, email, role, active=True):
    init_db(app)
    with app.app_context():
        user = User(
            external_id=external_id,
            name="Staff User",
            email=email,
            course="Computing",
            role=role,
            active=active,
        )
        user.set_password(VALID_PASSWORD)
        db.session.add(user)
        db.session.commit()


def _users(app):
    with app.app_context():
        return db.session.scalars(select(User).order_by(User.id)).all()


def test_student_can_register_and_password_is_hashed(client, app):
    init_db(app)
    response = _register(
        client,
        name="  Ada Student  ",
        email="  Ada@Uni.AC.UK ",
        course="  Computing  ",
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    assert client.get("/dashboard/student").status_code == 302

    users = _users(app)
    assert len(users) == 1
    user = users[0]
    assert user.role == "student"
    assert user.email == "ada@uni.ac.uk"
    assert user.name == "Ada Student"
    assert user.course == "Computing"
    assert user.check_password(VALID_PASSWORD)
    assert VALID_PASSWORD not in user.password_hash


def test_registration_page_has_no_role_field_and_ignores_posted_roles(client, app):
    init_db(app)
    page = client.get("/register")
    assert b'name="role"' not in page.data
    assert b"student account" in page.data.lower()

    officer = _register(client, email="officer-try@uni.ac.uk", role="officer")
    admin = _register(client, email="admin-try@uni.ac.uk", role="admin")
    assert officer.status_code == 302
    assert admin.status_code == 302
    assert {user.role for user in _users(app)} == {"student"}


def test_duplicate_email_is_rejected_regardless_of_case(client, app):
    init_db(app)
    assert _register(client, email="Student@Uni.ac.uk").status_code == 302
    duplicate = _register(client, email=" student@uni.ac.uk ")
    assert duplicate.status_code == 400
    assert b"already exists" in duplicate.data
    users = _users(app)
    assert len(users) == 1
    assert users[0].email == "student@uni.ac.uk"


def test_invalid_email_is_rejected(client, app):
    init_db(app)
    response = _register(client, email="not-an-email")
    assert response.status_code == 400
    assert b"Invalid email address." in response.data
    assert _users(app) == []


def test_weak_password_is_rejected(client, app):
    init_db(app)
    response = _register(
        client,
        password="student-pass-1!",
        confirm_password="student-pass-1!",
    )
    assert response.status_code == 400
    assert b"uppercase" in response.data
    assert b"student-pass-1!" not in response.data
    assert _users(app) == []


def test_password_confirmation_must_match(client, app):
    init_db(app)
    response = _register(client, confirm_password="Different-pass-1!")
    assert response.status_code == 400
    assert b"Passwords must match." in response.data
    assert _users(app) == []


def test_login_succeeds_with_normalised_email_and_no_remember_cookie(client, app):
    init_db(app)
    _register(client, email="ada@uni.ac.uk")
    response = _login(client, email="  Ada@Uni.AC.UK ")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard/student")
    cookies = " ".join(response.headers.getlist("Set-Cookie")).lower()
    assert "remember_token" not in cookies
    with client.session_transaction() as sess:
        assert sess.permanent is True
        assert "_remember" not in sess
        assert "_remember_seconds" not in sess
    page = client.get("/dashboard/student")
    assert page.status_code == 200
    assert b"Student dashboard" in page.data


def test_login_rejects_wrong_password_unknown_email_and_inactive_account(client, app):
    init_db(app)
    _register(client)
    _create_user(app, "INA-1", "inactive@uni.ac.uk", "student", active=False)

    wrong = _login(client, password="Wrong-password-1!")
    unknown = _login(client, email="nobody@uni.ac.uk")
    inactive = _login(client, email="inactive@uni.ac.uk")

    assert wrong.status_code == unknown.status_code == inactive.status_code == 401
    assert b"Incorrect email or password." in wrong.data
    assert b'class="flash flash-error"' in wrong.data
    assert b'role="alert"' in wrong.data
    assert b"Incorrect email or password." in unknown.data
    assert b"Incorrect email or password." in inactive.data
    assert b"Wrong-password-1!" not in wrong.data
    for response in (wrong, unknown, inactive):
        text = response.get_data(as_text=True).lower()
        assert "does not exist" not in text
        assert "disabled" not in text
        assert "account is inactive" not in text
    assert client.get("/dashboard/student").status_code == 302


def test_logout_requires_authentication_and_post(client, app):
    init_db(app)
    _register(client)
    anonymous = _post(client, "/logout", {}, token_path="/login")
    assert anonymous.status_code == 302
    assert "/login" in anonymous.headers["Location"]
    assert client.get("/logout").status_code == 405

    assert _login(client).status_code == 302
    logged_out = _post(client, "/logout", {}, token_path="/dashboard/student")
    assert logged_out.status_code == 302
    assert logged_out.headers["Location"].endswith("/")
    home = client.get("/")
    assert b"You have signed out." in home.data
    assert b'class="flash flash-success"' in home.data
    assert b'role="status"' in home.data
    assert b"flashes.js" in home.data
    dashboard = client.get("/dashboard/student")
    assert dashboard.status_code == 302
    assert "/login" in dashboard.headers["Location"]


def test_anonymous_dashboards_redirect_to_the_login_endpoint(client, app):
    assert app.login_manager.login_view == "auth.login"
    with app.test_request_context():
        from flask import url_for

        assert url_for("auth.login") == "/login"
    for path in ("/dashboard/student", "/dashboard/officer", "/dashboard/admin"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


def test_student_cannot_open_staff_dashboards(client, app):
    init_db(app)
    _register(client)
    assert _login(client).headers["Location"].endswith("/dashboard/student")
    assert client.get("/dashboard/student").status_code == 200
    assert client.get("/dashboard/officer").status_code == 403
    assert client.get("/dashboard/admin").status_code == 403


def test_officer_cannot_open_the_admin_dashboard(client, app):
    _create_user(app, "OFF-1", "officer@uni.ac.uk", "officer")
    response = _login(client, email="officer@uni.ac.uk")
    assert response.headers["Location"].endswith("/dashboard/officer")
    assert client.get("/dashboard/officer").status_code == 200
    assert b"Officer dashboard" in client.get("/dashboard/officer").data
    assert client.get("/dashboard/admin").status_code == 403
    assert client.get("/dashboard/student").status_code == 403


def test_administrator_can_open_the_admin_dashboard(client, app):
    _create_user(app, "ADM-1", "admin@uni.ac.uk", "admin")
    response = _login(client, email="admin@uni.ac.uk")
    assert response.headers["Location"].endswith("/dashboard/admin")
    page = client.get("/dashboard/admin")
    assert page.status_code == 200
    assert b"Admin dashboard" in page.data


def test_authenticated_user_is_redirected_away_from_login_and_registration(client, app):
    init_db(app)
    _register(client)
    _login(client)
    login_page = client.get("/login")
    register_page = client.get("/register")
    assert login_page.status_code == 302
    assert login_page.headers["Location"].endswith("/dashboard/student")
    assert register_page.status_code == 302
    assert register_page.headers["Location"].endswith("/dashboard/student")


def test_login_rate_limit_blocks_repeated_attempts(tmp_path):
    database = tmp_path / "rate-limit.db"
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": True,
            "LOGIN_RATE_LIMIT": "3 per minute",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + database.as_posix(),
        }
    )
    init_db(application)
    with application.app_context():
        limiter.reset()
    client = application.test_client()
    for _ in range(3):
        response = _login(client, email="missing@uni.ac.uk", password=VALID_PASSWORD)
        assert response.status_code == 401
    blocked = _login(client, email="missing@uni.ac.uk", password=VALID_PASSWORD)
    assert blocked.status_code == 429
    assert b"Too many sign-in attempts" in blocked.data


def test_csrf_protection_rejects_posts_without_a_token(client, app):
    assert app.config["WTF_CSRF_ENABLED"] is True
    assert app.config["WTF_CSRF_CHECK_DEFAULT"] is True
    assert client.post("/login", data={"email": "ada@uni.ac.uk", "password": VALID_PASSWORD}).status_code == 400
    assert client.post("/register", data={"email": "ada@uni.ac.uk"}).status_code == 400
    assert client.post("/logout").status_code == 400


def test_login_rejects_external_redirect_targets(client, app):
    assert safe_redirect_target("/dashboard/student?tab=open", "localhost") == (
        "/dashboard/student?tab=open"
    )
    assert safe_redirect_target("https://evil.example/phish", "localhost") is None
    assert safe_redirect_target("//evil.example", "localhost") is None
    assert safe_redirect_target("/\\evil.example", "localhost") is None
    assert safe_redirect_target("http://localhost@evil.example/", "localhost") is None
    assert (
        safe_redirect_target("http://localhost/dashboard/officer", "localhost")
        == "/dashboard/officer"
    )

    init_db(app)
    _register(client)
    login_page = client.get("/login?next=https://evil.example/phish")
    assert b"evil.example" not in login_page.data

    external = _login(client, next_url="https://evil.example/phish")
    assert external.status_code == 302
    assert "evil.example" not in external.headers["Location"]
    assert external.headers["Location"].endswith("/dashboard/student")

    _post(client, "/logout", {}, token_path="/dashboard/student")
    protocol_relative = _login(client, next_url="//evil.example/phish")
    assert "evil.example" not in protocol_relative.headers["Location"]
    assert protocol_relative.headers["Location"].endswith("/dashboard/student")

    _post(client, "/logout", {}, token_path="/dashboard/student")
    local = _login(client, next_url="/dashboard/student?tab=open")
    assert local.headers["Location"].endswith("/dashboard/student?tab=open")
