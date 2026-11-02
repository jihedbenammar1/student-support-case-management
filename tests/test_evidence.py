import os
import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import create_app, init_db
from app.access import get_evidence_for_current_user
from app.config import Config
from app.extensions import db
from app.files import resolve_upload_folder
from app.models import AuditLog, Case, Evidence, User
from app.security import start_authenticated_session

VALID_PASSWORD = "Student-pass-1!"
DESCRIPTION = "I need help arranging support for my coursework."
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_UPLOADS = PROJECT_ROOT / "uploads"
PDF = b"%PDF-1.4\n%UNIQUEBODYMARKER\n"
JPEG = b"\xff\xd8\xff\xe0" + b"jpeg-bytes"
PNG = b"\x89PNG\r\n\x1a\n" + b"png-bytes"


def _project_upload_snapshot():
    """Record filenames and sizes in the real uploads directory, if it exists."""
    if not PROJECT_UPLOADS.exists():
        return None
    snapshot = {}
    for path in PROJECT_UPLOADS.rglob("*"):
        if path.is_file():
            snapshot[path.relative_to(PROJECT_UPLOADS).as_posix()] = path.stat().st_size
    return snapshot


@pytest.fixture
def evidence_app(tmp_path):
    before_uploads = _project_upload_snapshot()
    upload_dir = tmp_path / "uploads"
    database = tmp_path / "evidence.db"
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
    assert PROJECT_ROOT.resolve() not in resolved.parents
    yield application
    assert _project_upload_snapshot() == before_uploads


@pytest.fixture
def evidence_client(evidence_app):
    return evidence_app.test_client()


def _csrf(client, path):
    page = client.get(path)
    assert page.status_code == 200, page.status_code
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


def _register(client, email, name):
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


def _login(client, email):
    response = _post(client, "/login", {"email": email, "password": VALID_PASSWORD})
    assert response.status_code == 302


def _student(client, email, name):
    _register(client, email, name)
    _login(client, email)


def _create_case(client):
    response = _post(
        client,
        "/cases/new",
        {"category": "Academic", "description": DESCRIPTION},
    )
    assert response.status_code == 302
    return _path(response).rsplit("/", 1)[-1]


def _path(response):
    location = response.headers["Location"]
    if location.startswith("http"):
        return urlparse(location).path
    return location


def _upload(client, reference, payload, filename, content_type=None, token_path=None):
    token = _csrf(client, token_path or f"/cases/{reference}")
    file_part = (BytesIO(payload), filename, content_type) if content_type else (BytesIO(payload), filename)
    return client.post(
        f"/cases/{reference}/evidence",
        data={"csrf_token": token, "evidence": file_part},
    )


def _evidence_rows(app):
    with app.app_context():
        rows = db.session.scalars(select(Evidence).order_by(Evidence.id)).all()
        return [
            {
                "id": row.id,
                "case_id": row.case_id,
                "stored_name": row.stored_name,
                "original_name": row.original_name,
                "size_bytes": row.size_bytes,
                "uploaded_by_id": row.uploaded_by_id,
            }
            for row in rows
        ]


def _stored_files(app):
    folder = Path(app.config["UPLOAD_FOLDER"])
    if not folder.exists():
        return []
    return [path for path in folder.rglob("*") if path.is_file()]


def _assert_private_storage(app):
    root = Path(app.config["UPLOAD_FOLDER"]).resolve()
    assert root.is_absolute()
    assert root != PROJECT_UPLOADS.resolve()
    assert PROJECT_ROOT.resolve() not in root.parents
    project_files = _project_upload_snapshot() or {}
    stored = _stored_files(app)
    assert stored
    for path in stored:
        resolved = path.resolve()
        assert resolved.parent == root
        assert not path.name.endswith(".partial")
        assert ".." not in path.name
        assert PROJECT_UPLOADS.resolve() not in resolved.parents
        assert path.name not in project_files
        assert not (PROJECT_UPLOADS / path.name).exists()


def _user(external_id, email, role):
    user = User(
        external_id=external_id,
        name=role.title() + " User",
        email=email,
        course="Computing",
        role=role,
    )
    user.set_password(VALID_PASSWORD)
    return user


def test_request_limit_is_larger_than_the_file_limit():
    assert Config.MAX_EVIDENCE_BYTES == 5 * 1024 * 1024
    assert Config.MAX_UPLOAD_OVERHEAD_BYTES == 64 * 1024
    assert Config.MAX_CONTENT_LENGTH == 5 * 1024 * 1024 + 64 * 1024
    config_source = (PROJECT_ROOT / "app" / "config.py").read_text(encoding="utf-8")
    example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    assert 'os.environ.get("MAX_CONTENT_LENGTH"' not in config_source
    assert "5242880" not in example


def test_upload_paths_cannot_enter_static_or_templates(tmp_path):
    resolved = resolve_upload_folder("uploads", str(PROJECT_ROOT))
    assert os.path.normcase(resolved) == os.path.normcase(
        os.path.abspath(PROJECT_ROOT / "uploads")
    )
    absolute = resolve_upload_folder(str(tmp_path / "uploads"), str(PROJECT_ROOT))
    assert os.path.normcase(absolute) == os.path.normcase(os.path.abspath(tmp_path / "uploads"))
    with pytest.raises(RuntimeError, match="UPLOAD_FOLDER"):
        resolve_upload_folder("app/static/evidence", str(PROJECT_ROOT))
    with pytest.raises(RuntimeError, match="UPLOAD_FOLDER"):
        resolve_upload_folder("app/templates/evidence", str(PROJECT_ROOT))
    assert not (PROJECT_ROOT / "app" / "static" / "evidence").exists()
    assert not (PROJECT_ROOT / "app" / "templates" / "evidence").exists()


def test_valid_pdf_upload_is_private_and_audited(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    page = evidence_client.get(f"/cases/{reference}")
    assert b"multipart/form-data" in page.data
    assert b"PDF, JPEG, or PNG" in page.data
    assert b"5 MiB" in page.data

    response = _upload(
        evidence_client,
        reference,
        PDF,
        "private-diagnosis.pdf",
        content_type="text/html",
    )
    assert response.status_code == 302
    rows = _evidence_rows(evidence_app)
    assert len(rows) == 1
    stored = rows[0]
    assert stored["original_name"] == "private-diagnosis.pdf"
    assert stored["size_bytes"] == len(PDF)
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", stored["stored_name"])
    saved = Path(evidence_app.config["UPLOAD_FOLDER"]) / stored["stored_name"]
    assert saved.read_bytes() == PDF
    _assert_private_storage(evidence_app)
    with evidence_app.app_context():
        student = db.session.scalar(select(User).where(User.email == "ada@uni.ac.uk"))
        log = db.session.scalar(select(AuditLog).where(AuditLog.action == "evidence_uploaded"))
        assert stored["uploaded_by_id"] == student.id
        assert log.record_type == "evidence"
        assert log.record_id == str(stored["id"])
        assert log.user_id == student.id
        assert log.details == f"pdf {len(PDF)}"
        assert "private-diagnosis" not in log.details
        assert "UNIQUEBODYMARKER" not in log.details
        assert str(evidence_app.config["UPLOAD_FOLDER"]) not in log.details


def test_valid_jpeg_upload(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    jpg = _upload(evidence_client, reference, JPEG, "photo.jpg")
    jpeg = _upload(evidence_client, reference, JPEG, "photo.jpeg")
    assert jpg.status_code == jpeg.status_code == 302
    names = [row["stored_name"] for row in _evidence_rows(evidence_app)]
    assert any(name.endswith(".jpg") for name in names)
    assert any(name.endswith(".jpeg") for name in names)
    download = evidence_client.get(f"/cases/{reference}/evidence/{names[0]}")
    assert download.mimetype == "image/jpeg"


def test_valid_png_upload(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    response = _upload(evidence_client, reference, PNG, "scan.png")
    assert response.status_code == 302
    stored = _evidence_rows(evidence_app)[0]["stored_name"]
    download = evidence_client.get(f"/cases/{reference}/evidence/{stored}")
    assert download.status_code == 200
    assert download.data == PNG
    assert download.mimetype == "image/png"


def test_download_returns_bytes_and_security_headers(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    assert _upload(evidence_client, reference, PDF, "letter.pdf").status_code == 302
    stored = _evidence_rows(evidence_app)[0]
    response = evidence_client.get(f"/cases/{reference}/evidence/{stored['stored_name']}")
    assert response.status_code == 200
    assert response.data == PDF
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    cache_control = response.headers["Cache-Control"]
    assert "private" in cache_control
    assert "no-store" in cache_control
    assert response.headers["Content-Disposition"].startswith("attachment")
    assert "letter.pdf" in response.headers["Content-Disposition"]
    assert response.mimetype == "application/pdf"


def test_invalid_extension_is_rejected(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    text = _upload(evidence_client, reference, b"hello", "notes.txt")
    double = _upload(evidence_client, reference, PDF, "file.pdf.exe")
    assert text.status_code == double.status_code == 400
    assert b"PDF, JPEG, or PNG" in text.data
    assert _evidence_rows(evidence_app) == []
    assert _stored_files(evidence_app) == []


def test_extension_signature_mismatch_is_rejected(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    response = _upload(evidence_client, reference, PNG, "statement.pdf")
    assert response.status_code == 400
    assert b"do not match" in response.data
    assert _evidence_rows(evidence_app) == []
    assert not any(path.name.endswith(".partial") for path in _stored_files(evidence_app))


def test_empty_file_is_rejected(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    response = _upload(evidence_client, reference, b"", "empty.pdf")
    assert response.status_code == 400
    assert b"empty" in response.data
    assert _evidence_rows(evidence_app) == []
    assert not any(path.name.endswith(".partial") for path in _stored_files(evidence_app))


def test_sixth_file_is_rejected(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    for index in range(5):
        response = _upload(evidence_client, reference, PDF, f"file-{index}.pdf")
        assert response.status_code == 302
    extra = _upload(evidence_client, reference, PDF, "file-6.pdf")
    assert extra.status_code == 400
    assert b"already has five files" in extra.data
    assert len(_evidence_rows(evidence_app)) == 5
    assert len(_stored_files(evidence_app)) == 5
    assert not any(path.name.endswith(".partial") for path in _stored_files(evidence_app))


def test_two_files_in_one_field_save_nothing(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    token = _csrf(evidence_client, f"/cases/{reference}")
    response = evidence_client.post(
        f"/cases/{reference}/evidence",
        data={
            "csrf_token": token,
            "evidence": [
                (BytesIO(PDF), "one.pdf"),
                (BytesIO(PNG), "two.png"),
            ],
        },
    )
    assert response.status_code == 400
    assert b"one file" in response.data.lower()
    assert _evidence_rows(evidence_app) == []
    assert _stored_files(evidence_app) == []


def test_multiple_file_parts_save_nothing(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    token = _csrf(evidence_client, f"/cases/{reference}")
    response = evidence_client.post(
        f"/cases/{reference}/evidence",
        data={
            "csrf_token": token,
            "evidence": (BytesIO(PDF), "one.pdf"),
            "other": (BytesIO(PNG), "two.png"),
        },
    )
    assert response.status_code == 400
    assert b"one file" in response.data.lower()
    assert _evidence_rows(evidence_app) == []
    assert _stored_files(evidence_app) == []


def test_path_style_filename_does_not_escape_storage(evidence_app, evidence_client, tmp_path):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    response = _upload(evidence_client, reference, PDF, r"..\..\private-diagnosis.pdf")
    assert response.status_code == 302
    row = _evidence_rows(evidence_app)[0]
    assert row["original_name"] == "private-diagnosis.pdf"
    assert "/" not in row["original_name"]
    assert "\\" not in row["original_name"]
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", row["stored_name"])
    upload_root = Path(evidence_app.config["UPLOAD_FOLDER"]).resolve()
    saved = _stored_files(evidence_app)
    assert len(saved) == 1
    assert saved[0].name == row["stored_name"]
    assert saved[0].resolve().parent == upload_root
    assert not (tmp_path / "private-diagnosis.pdf").exists()
    assert not (PROJECT_ROOT / "private-diagnosis.pdf").exists()
    _assert_private_storage(evidence_app)


def test_missing_csrf_token_is_rejected(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    response = evidence_client.post(
        f"/cases/{reference}/evidence",
        data={"evidence": (BytesIO(PDF), "letter.pdf")},
    )
    assert response.status_code == 400
    assert _evidence_rows(evidence_app) == []
    assert _stored_files(evidence_app) == []


def test_anonymous_evidence_requests_redirect_to_login(evidence_client):
    download = evidence_client.get("/cases/abcdefabcdefabcd/evidence/file.pdf")
    assert download.status_code == 302
    assert "/login" in download.headers["Location"]
    token = _csrf(evidence_client, "/login")
    posted = evidence_client.post(
        "/cases/abcdefabcdefabcd/evidence",
        data={"csrf_token": token, "evidence": (BytesIO(PDF), "letter.pdf")},
    )
    assert posted.status_code == 302
    assert "/login" in posted.headers["Location"]


def test_another_student_receives_a_generic_not_found(evidence_app, evidence_client):
    init_db(evidence_app)
    ben = evidence_app.test_client()
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    _student(ben, "ben@uni.ac.uk", "Ben Student")
    reference = _create_case(evidence_client)
    assert _upload(evidence_client, reference, PDF, "ada-private.pdf").status_code == 302
    stored = _evidence_rows(evidence_app)[0]["stored_name"]
    viewed = ben.get(f"/cases/{reference}/evidence/{stored}")
    uploaded = _upload(ben, reference, PDF, "ben.pdf", token_path="/dashboard/student")
    assert viewed.status_code == uploaded.status_code == 404
    for response in (viewed, uploaded):
        assert b"Page not available" in response.data
        assert b"UNIQUEBODYMARKER" not in response.data
        assert b"ada-private.pdf" not in response.data
    assert len(_evidence_rows(evidence_app)) == 1


def test_same_student_cannot_download_evidence_through_another_case(
    evidence_app, evidence_client
):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    case_a = _create_case(evidence_client)
    case_b = _create_case(evidence_client)
    assert _upload(evidence_client, case_a, PDF, "case-a.pdf").status_code == 302
    stored = _evidence_rows(evidence_app)[0]["stored_name"]
    response = evidence_client.get(f"/cases/{case_b}/evidence/{stored}")
    assert response.status_code == 404
    assert b"Page not available" in response.data
    assert b"UNIQUEBODYMARKER" not in response.data
    assert b"case-a.pdf" not in response.data
    assert len(_evidence_rows(evidence_app)) == 1
    assert len(_stored_files(evidence_app)) == 1


def test_assigned_officer_download_route_is_forbidden(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    assert _upload(evidence_client, reference, PDF, "letter.pdf").status_code == 302
    stored = _evidence_rows(evidence_app)[0]["stored_name"]
    with evidence_app.app_context():
        officer = _user("OFF-9", "assigned-officer@uni.ac.uk", "officer")
        db.session.add(officer)
        db.session.flush()
        case = db.session.scalar(select(Case).where(Case.reference == reference))
        case.assigned_officer_id = officer.id
        db.session.commit()
    officer_client = evidence_app.test_client()
    _login(officer_client, "assigned-officer@uni.ac.uk")
    download = officer_client.get(f"/cases/{reference}/evidence/{stored}")
    assert download.status_code == 403
    assert download.data != PDF
    assert len(_evidence_rows(evidence_app)) == 1


def test_officer_and_admin_routes_are_forbidden(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    assert _upload(evidence_client, reference, PDF, "letter.pdf").status_code == 302
    stored = _evidence_rows(evidence_app)[0]["stored_name"]
    with evidence_app.app_context():
        db.session.add(_user("OFF-1", "officer@uni.ac.uk", "officer"))
        db.session.add(_user("ADM-1", "admin@uni.ac.uk", "admin"))
        db.session.commit()
    for email, dashboard in (
        ("officer@uni.ac.uk", "/dashboard/officer"),
        ("admin@uni.ac.uk", "/dashboard/admin"),
    ):
        client = evidence_app.test_client()
        _login(client, email)
        download = client.get(f"/cases/{reference}/evidence/{stored}")
        token = _csrf(client, dashboard)
        upload = client.post(
            f"/cases/{reference}/evidence",
            data={"csrf_token": token, "evidence": (BytesIO(PDF), "staff.pdf")},
        )
        assert download.status_code == upload.status_code == 403
        assert download.data != PDF
    assert len(_evidence_rows(evidence_app)) == 1


def test_helper_allows_an_assigned_officer_and_an_admin(evidence_app):
    init_db(evidence_app)
    with evidence_app.app_context():
        student = _user("STU-1", "ada@uni.ac.uk", "student")
        officer = _user("OFF-1", "officer@uni.ac.uk", "officer")
        other_officer = _user("OFF-2", "other-officer@uni.ac.uk", "officer")
        admin = _user("ADM-1", "admin@uni.ac.uk", "admin")
        db.session.add_all([student, officer, other_officer, admin])
        db.session.flush()
        case = Case(
            student_id=student.id,
            category="Wellbeing",
            description=DESCRIPTION,
            status="New",
            assigned_officer_id=officer.id,
        )
        db.session.add(case)
        db.session.flush()
        evidence = Evidence(
            case_id=case.id,
            stored_name="ab" * 16 + ".pdf",
            original_name="note.pdf",
            size_bytes=8,
            uploaded_by_id=student.id,
        )
        db.session.add(evidence)
        db.session.commit()
        reference = case.reference
        stored_name = evidence.stored_name
        ids = {
            "officer": officer.id,
            "other": other_officer.id,
            "admin": admin.id,
        }
    with evidence_app.test_request_context():
        assert start_authenticated_session(db.session.get(User, ids["officer"]))
        found = get_evidence_for_current_user(reference, stored_name)
        assert found is not None
        assert found.stored_name == stored_name
    with evidence_app.test_request_context():
        assert start_authenticated_session(db.session.get(User, ids["admin"]))
        assert get_evidence_for_current_user(reference, stored_name) is not None
    with evidence_app.test_request_context():
        assert start_authenticated_session(db.session.get(User, ids["other"]))
        assert get_evidence_for_current_user(reference, stored_name) is None


def test_database_commit_failure_deletes_the_file(evidence_app, evidence_client, monkeypatch):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    token = _csrf(evidence_client, f"/cases/{reference}")

    def fail_commit(self):
        raise RuntimeError("database commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = evidence_client.post(
        f"/cases/{reference}/evidence",
        data={"csrf_token": token, "evidence": (BytesIO(PDF), "letter.pdf")},
    )
    assert response.status_code == 400
    assert b"could not be accepted" in response.data.lower()
    assert b"database commit failed" not in response.data
    assert _evidence_rows(evidence_app) == []
    assert _stored_files(evidence_app) == []


def test_request_over_the_body_limit_returns_413(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    evidence_app.config["MAX_CONTENT_LENGTH"] = 80
    token = _csrf(evidence_client, f"/cases/{reference}")
    response = evidence_client.post(
        f"/cases/{reference}/evidence",
        data={"csrf_token": token, "evidence": (BytesIO(b"%PDF" + b"x" * 200), "big.pdf")},
    )
    assert response.status_code == 413
    assert b"Upload too large" in response.data
    assert _evidence_rows(evidence_app) == []
    assert _stored_files(evidence_app) == []


def test_exact_file_size_is_accepted_and_one_extra_byte_is_rejected(evidence_app, evidence_client):
    init_db(evidence_app)
    _student(evidence_client, "ada@uni.ac.uk", "Ada Student")
    reference = _create_case(evidence_client)
    exact = b"%PDF-1.4\n" + b"a" * 16
    evidence_app.config["MAX_EVIDENCE_BYTES"] = len(exact)
    accepted = _upload(evidence_client, reference, exact, "exact.pdf")
    assert accepted.status_code == 302
    assert _evidence_rows(evidence_app)[0]["size_bytes"] == len(exact)
    rejected = _upload(evidence_client, reference, exact + b"b", "over.pdf")
    assert rejected.status_code == 400
    assert b"larger than the allowed size" in rejected.data
    assert len(_evidence_rows(evidence_app)) == 1
    assert len(_stored_files(evidence_app)) == 1
    assert not any(path.name.endswith(".partial") for path in _stored_files(evidence_app))
