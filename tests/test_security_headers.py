import re
from pathlib import Path

from sqlalchemy import select

from app import create_app, init_db
from app.extensions import db
from app.models import Case, Evidence, User

VALID_PASSWORD = "Student-pass-1!"
PDF = b"%PDF-1.4\n%HEADER-TEST-BODY\n"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_UPLOADS = PROJECT_ROOT / "uploads"
CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"


def _project_upload_snapshot():
    if not PROJECT_UPLOADS.exists():
        return None
    snapshot = {}
    for path in PROJECT_UPLOADS.rglob("*"):
        if path.is_file():
            snapshot[path.relative_to(PROJECT_UPLOADS).as_posix()] = path.stat().st_size
    return snapshot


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


def _assert_security_headers(response):
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    policy = response.headers["Content-Security-Policy"]
    assert policy == CSP
    assert "frame-ancestors 'none'" in policy
    assert "unsafe-inline" not in policy
    assert "unsafe-eval" not in policy
    assert "Strict-Transport-Security" not in response.headers
    location = response.headers.get("Location", "")
    assert not location.lower().startswith("https://")


def _register_and_login(client, email, name):
    _post(
        client,
        "/register",
        {
            "name": name,
            "email": email,
            "course": "Computing",
            "password": VALID_PASSWORD,
            "confirm_password": VALID_PASSWORD,
        },
    )
    return _post(client, "/login", {"email": email, "password": VALID_PASSWORD})


def _add_user(app, external_id, email, role, name):
    with app.app_context():
        user = User(
            external_id=external_id,
            name=name,
            email=email,
            course=None,
            role=role,
            active=True,
        )
        user.set_password(VALID_PASSWORD)
        db.session.add(user)
        db.session.commit()


def test_login_page_has_security_headers(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert b"<h1>Sign in</h1>" in response.data
    _assert_security_headers(response)


def test_student_page_has_security_headers(client, app):
    init_db(app)
    _register_and_login(client, "ada@uni.ac.uk", "Ada Student")
    response = client.get("/dashboard/student")
    assert response.status_code == 200
    assert b"<h1>Student dashboard</h1>" in response.data
    _assert_security_headers(response)


def test_officer_page_has_security_headers(client, app):
    init_db(app)
    _add_user(app, "O-" + "a" * 16, "officer@uni.ac.uk", "officer", "Officer Ada")
    login = _post(client, "/login", {"email": "officer@uni.ac.uk", "password": VALID_PASSWORD})
    assert login.status_code == 302
    response = client.get("/dashboard/officer")
    assert response.status_code == 200
    assert b"<h1>Officer dashboard</h1>" in response.data
    _assert_security_headers(response)


def test_administrator_page_has_security_headers(client, app):
    init_db(app)
    _add_user(app, "A-" + "b" * 16, "admin@uni.ac.uk", "admin", "Admin Ada")
    login = _post(client, "/login", {"email": "admin@uni.ac.uk", "password": VALID_PASSWORD})
    assert login.status_code == 302
    response = client.get("/dashboard/admin")
    assert response.status_code == 200
    assert b"<h1>Admin dashboard</h1>" in response.data
    _assert_security_headers(response)


def test_login_redirect_has_security_headers(client, app):
    init_db(app)
    response = _register_and_login(client, "ada@uni.ac.uk", "Ada Student")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard/student")
    _assert_security_headers(response)


def test_forbidden_response_has_security_headers(client, app):
    init_db(app)
    _register_and_login(client, "ada@uni.ac.uk", "Ada Student")
    response = client.get("/dashboard/admin")
    assert response.status_code == 403
    assert b"Forbidden" in response.data
    _assert_security_headers(response)


def test_not_found_response_has_security_headers(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert b"Page not available" in response.data
    _assert_security_headers(response)


def test_csrf_failure_has_security_headers(client):
    response = client.post(
        "/login",
        data={"email": "ada@uni.ac.uk", "password": VALID_PASSWORD},
    )
    assert response.status_code == 400
    _assert_security_headers(response)


def test_evidence_download_keeps_private_cache_headers(tmp_path):
    before_uploads = _project_upload_snapshot()
    upload_dir = tmp_path / "uploads"
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + (tmp_path / "headers.db").as_posix(),
            "UPLOAD_FOLDER": str(upload_dir),
        }
    )
    resolved = Path(application.config["UPLOAD_FOLDER"]).resolve()
    assert resolved == upload_dir.resolve()
    assert PROJECT_ROOT.resolve() not in resolved.parents
    init_db(application)
    stored_name = "c" * 32 + ".pdf"
    reference = "d" * 16
    upload_dir.mkdir()
    (upload_dir / stored_name).write_bytes(PDF)
    with application.app_context():
        student = User(
            external_id="S-" + "e" * 16,
            name="Ada Student",
            email="ada@uni.ac.uk",
            course="Computing",
            role="student",
            active=True,
        )
        student.set_password(VALID_PASSWORD)
        db.session.add(student)
        db.session.flush()
        case = Case(
            reference=reference,
            student_id=student.id,
            category="Academic",
            description="Temporary header-test request.",
            status="New",
        )
        db.session.add(case)
        db.session.flush()
        db.session.add(
            Evidence(
                case_id=case.id,
                stored_name=stored_name,
                original_name="letter.pdf",
                size_bytes=len(PDF),
                uploaded_by_id=student.id,
            )
        )
        db.session.commit()
    client = application.test_client()
    login = _post(client, "/login", {"email": "ada@uni.ac.uk", "password": VALID_PASSWORD})
    assert login.status_code == 302
    response = client.get(f"/cases/{reference}/evidence/{stored_name}")
    assert response.status_code == 200
    assert response.data == PDF
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "attachment" in response.headers["Content-Disposition"]
    _assert_security_headers(response)
    with application.app_context():
        assert db.session.scalar(select(Evidence.stored_name)) == stored_name
    assert _project_upload_snapshot() == before_uploads


def test_local_http_requests_are_not_redirected_to_https(client, app):
    assert app.config["SESSION_COOKIE_SECURE"] is False
    login = client.get("/login")
    health = client.get("/health")
    assert login.status_code == 200
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok"}
    _assert_security_headers(login)
    _assert_security_headers(health)
