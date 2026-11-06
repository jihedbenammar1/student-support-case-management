import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import create_app, init_db
from app.config import Config
from app.extensions import db
from app.models import AuditLog, Case, Evidence, User

VALID_PASSWORD = "Student-pass-1!"
DESCRIPTION = "I need help arranging support for my coursework."
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_UPLOADS = PROJECT_ROOT / "uploads"
PDF = b"%PDF-1.4\n%combined-request\n"
JPEG = b"\xff\xd8\xff\xe0" + b"jpeg-bytes"
PNG = b"\x89PNG\r\n\x1a\n" + b"png-bytes"


def _project_upload_snapshot():
    if not PROJECT_UPLOADS.exists():
        return None
    snapshot = {}
    for path in PROJECT_UPLOADS.rglob("*"):
        if path.is_file():
            snapshot[path.relative_to(PROJECT_UPLOADS).as_posix()] = path.stat().st_size
    return snapshot


def _submission_app(tmp_path):
    before_uploads = _project_upload_snapshot()
    upload_dir = tmp_path / "uploads"
    database = tmp_path / "submission.db"
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + database.as_posix(),
            "UPLOAD_FOLDER": str(upload_dir),
        }
    )
    resolved = Path(application.config["UPLOAD_FOLDER"]).resolve()
    assert resolved == upload_dir.resolve()
    assert resolved != PROJECT_UPLOADS.resolve()
    return application, before_uploads


def _csrf(client, path):
    page = client.get(path)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    if match is None:
        match = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', html)
    assert match is not None
    return match.group(1)


def _register_and_login(client):
    token = _csrf(client, "/register")
    client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": "Ada Student",
            "email": "ada@uni.ac.uk",
            "course": "Computing",
            "password": VALID_PASSWORD,
            "confirm_password": VALID_PASSWORD,
        },
    )
    login = _csrf(client, "/login")
    response = client.post(
        "/login",
        data={"csrf_token": login, "email": "ada@uni.ac.uk", "password": VALID_PASSWORD},
    )
    assert response.status_code == 302


def _submit(client, files=None, **overrides):
    token = _csrf(client, "/cases/new")
    data = {
        "csrf_token": token,
        "category": "Academic",
        "description": DESCRIPTION,
    }
    data.update(overrides)
    if files:
        data["evidence"] = files
    return client.post("/cases/new", data=data)


def _cases(app):
    with app.app_context():
        return db.session.scalars(select(Case).order_by(Case.id)).all()


def _evidence(app):
    with app.app_context():
        rows = db.session.scalars(select(Evidence).order_by(Evidence.id)).all()
        return [
            {
                "stored_name": row.stored_name,
                "original_name": row.original_name,
                "size_bytes": row.size_bytes,
                "case_id": row.case_id,
            }
            for row in rows
        ]


def _audits(app):
    with app.app_context():
        rows = db.session.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        return [(row.action, row.record_type, row.details) for row in rows]


def _stored_files(app):
    root = Path(app.config["UPLOAD_FOLDER"])
    if not root.exists():
        return []
    return [path for path in root.iterdir() if path.is_file()]


def test_combined_limits_stay_separate_from_the_single_file_cap():
    assert Config.MAX_CONTENT_LENGTH == 5 * 1024 * 1024 + 64 * 1024
    assert Config.MAX_CASE_SUBMISSION_BYTES == (
        5 * Config.MAX_EVIDENCE_BYTES + 5 * Config.MAX_UPLOAD_OVERHEAD_BYTES
    )
    assert Config.MAX_CASE_SUBMISSION_BYTES > Config.MAX_CONTENT_LENGTH


def test_case_without_evidence_creates_one_audit(tmp_path):
    app, before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    response = _submit(client)
    assert response.status_code == 302
    assert len(_cases(app)) == 1
    assert _evidence(app) == []
    assert _stored_files(app) == []
    assert _audits(app) == [("case_created", "case", "Academic")]
    assert _project_upload_snapshot() == before


def test_case_with_one_valid_file_is_audited_without_the_filename(tmp_path):
    app, before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    response = _submit(client, files=[(BytesIO(PDF), "private-letter.pdf")])
    assert response.status_code == 302
    stored = _evidence(app)
    assert len(_cases(app)) == 1
    assert len(stored) == 1
    assert stored[0]["original_name"] == "private-letter.pdf"
    assert stored[0]["case_id"] == _cases(app)[0].id
    audits = _audits(app)
    assert audits[0] == ("case_created", "case", "Academic")
    assert audits[1][0] == "evidence_uploaded"
    assert audits[1][1] == "evidence"
    assert audits[1][2] == f"pdf {stored[0]['size_bytes']}"
    assert "private-letter" not in audits[1][2]
    assert DESCRIPTION not in audits[1][2]
    assert len(_stored_files(app)) == 1
    page = client.get(urlparse(response.headers["Location"]).path)
    assert b"private-letter.pdf" in page.data
    assert _project_upload_snapshot() == before


def test_case_with_multiple_valid_files(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    response = _submit(
        client,
        files=[
            (BytesIO(PDF), "one.pdf"),
            (BytesIO(JPEG), "two.jpg"),
            (BytesIO(PNG), "three.png"),
        ],
    )
    assert response.status_code == 302
    names = [row["original_name"] for row in _evidence(app)]
    assert names == ["one.pdf", "two.jpg", "three.png"]
    assert len(_stored_files(app)) == 3
    assert [item[0] for item in _audits(app)] == [
        "case_created",
        "evidence_uploaded",
        "evidence_uploaded",
        "evidence_uploaded",
    ]


def test_more_than_five_files_leave_no_case(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    files = [(BytesIO(PDF), f"file-{index}.pdf") for index in range(6)]
    response = _submit(client, files=files)
    assert response.status_code == 400
    assert b"at most five" in response.data.lower()
    assert _cases(app) == []
    assert _evidence(app) == []
    assert _stored_files(app) == []


def test_unsupported_type_and_bad_signature_leave_nothing(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    text = _submit(client, files=[(BytesIO(b"hello"), "notes.txt")])
    mismatch = _submit(client, files=[(BytesIO(PNG), "statement.pdf")])
    assert text.status_code == mismatch.status_code == 400
    assert _cases(app) == []
    assert _evidence(app) == []
    assert _stored_files(app) == []
    assert not any(path.name.endswith(".partial") for path in _stored_files(app))


def test_oversized_file_leaves_no_case(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    app.config["MAX_EVIDENCE_BYTES"] = 12
    client = app.test_client()
    _register_and_login(client)
    response = _submit(client, files=[(BytesIO(PDF), "big.pdf")])
    assert response.status_code == 400
    assert b"larger than the allowed size" in response.data
    assert _cases(app) == []
    assert _stored_files(app) == []


def test_aggregate_request_over_the_combined_limit_returns_413(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    app.config["MAX_CASE_SUBMISSION_BYTES"] = 80
    client = app.test_client()
    _register_and_login(client)
    token = _csrf(client, "/cases/new")
    response = client.post(
        "/cases/new",
        data={
            "csrf_token": token,
            "category": "Academic",
            "description": DESCRIPTION,
            "evidence": (BytesIO(PDF + b"x" * 200), "big.pdf"),
        },
    )
    assert response.status_code == 413
    assert b"Upload too large" in response.data
    assert _cases(app) == []
    assert _stored_files(app) == []


def test_standalone_evidence_route_keeps_the_smaller_limit_and_still_accepts_one_file(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    app.config["MAX_CONTENT_LENGTH"] = 80
    app.config["MAX_CASE_SUBMISSION_BYTES"] = 20000
    created = _submit(client, files=[(BytesIO(PDF), "with-request.pdf")])
    assert created.status_code == 302
    reference = urlparse(created.headers["Location"]).path.rsplit("/", 1)[-1]
    token = _csrf(client, f"/cases/{reference}")
    later = client.post(
        f"/cases/{reference}/evidence",
        data={"csrf_token": token, "evidence": (BytesIO(PDF), "later.pdf")},
    )
    assert later.status_code == 413
    app.config["MAX_CONTENT_LENGTH"] = Config.MAX_CONTENT_LENGTH
    accepted = client.post(
        f"/cases/{reference}/evidence",
        data={"csrf_token": token, "evidence": (BytesIO(JPEG), "later.jpg")},
    )
    assert accepted.status_code == 302
    names = [row["original_name"] for row in _evidence(app)]
    assert names == ["with-request.pdf", "later.jpg"]


def test_anonymous_and_officer_submissions_are_rejected(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    anonymous = app.test_client()
    token = _csrf(anonymous, "/login")
    guest = anonymous.post(
        "/cases/new",
        data={
            "csrf_token": token,
            "category": "Academic",
            "description": DESCRIPTION,
            "evidence": (BytesIO(PDF), "guest.pdf"),
        },
    )
    assert guest.status_code == 302
    assert "/login" in guest.headers["Location"]
    with app.app_context():
        officer = User(
            external_id="O-" + "ab" * 8,
            name="Owen Officer",
            email="owen@uni.ac.uk",
            role="officer",
            active=True,
        )
        officer.set_password(VALID_PASSWORD)
        db.session.add(officer)
        db.session.commit()
    officer_client = app.test_client()
    login = _csrf(officer_client, "/login")
    assert officer_client.post(
        "/login",
        data={"csrf_token": login, "email": "owen@uni.ac.uk", "password": VALID_PASSWORD},
    ).status_code == 302
    page = _csrf(officer_client, "/dashboard/officer")
    denied = officer_client.post(
        "/cases/new",
        data={
            "csrf_token": page,
            "category": "Academic",
            "description": DESCRIPTION,
            "evidence": (BytesIO(PDF), "officer.pdf"),
        },
    )
    assert denied.status_code == 403
    assert _cases(app) == []
    assert _stored_files(app) == []


def test_missing_csrf_on_combined_submission_stores_nothing(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    response = client.post(
        "/cases/new",
        data={
            "category": "Academic",
            "description": DESCRIPTION,
            "evidence": (BytesIO(PDF), "letter.pdf"),
        },
    )
    assert response.status_code == 400
    assert _cases(app) == []
    assert _evidence(app) == []
    assert _stored_files(app) == []


def test_invalid_attachment_after_a_valid_file_rolls_back_everything(tmp_path):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    response = _submit(
        client,
        files=[(BytesIO(PDF), "good.pdf"), (BytesIO(b"not-a-pdf"), "bad.pdf")],
    )
    assert response.status_code == 400
    assert _cases(app) == []
    assert _evidence(app) == []
    assert _stored_files(app) == []


def test_database_commit_failure_removes_the_new_case_and_files(tmp_path, monkeypatch):
    app, _before = _submission_app(tmp_path)
    init_db(app)
    client = app.test_client()
    _register_and_login(client)
    token = _csrf(client, "/cases/new")

    def fail_commit(self):
        raise RuntimeError("database commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = client.post(
        "/cases/new",
        data={
            "csrf_token": token,
            "category": "Academic",
            "description": DESCRIPTION,
            "evidence": (BytesIO(PDF), "letter.pdf"),
        },
    )
    assert response.status_code == 400
    assert b"Could not submit the request" in response.data
    assert b"database commit failed" not in response.data
    assert _cases(app) == []
    assert _evidence(app) == []
    assert _stored_files(app) == []
