import re
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import create_app, init_db
from app.extensions import db
from app.models import AuditLog, Case, Evidence, Note, User

VALID_PASSWORD = "Student-pass-1!"
OFFICER_PASSWORD = "Officer-pass-1!"
DESCRIPTION = "I need help arranging support for my coursework."
NOTE_TEXT = "Private staff observation about this student."
PDF = b"%PDF-1.4\n%UNIQUEBODYMARKER\n"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_UPLOADS = PROJECT_ROOT / "uploads"


def _project_upload_snapshot():
    if not PROJECT_UPLOADS.exists():
        return None
    snapshot = {}
    for path in PROJECT_UPLOADS.rglob("*"):
        if path.is_file():
            snapshot[path.relative_to(PROJECT_UPLOADS).as_posix()] = path.stat().st_size
    return snapshot


@pytest.fixture
def officer_app(tmp_path):
    before_uploads = _project_upload_snapshot()
    upload_dir = tmp_path / "uploads"
    database = tmp_path / "officer.db"
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + database.as_posix(),
            "UPLOAD_FOLDER": str(upload_dir),
            "NOTES_FERNET_KEY": Fernet.generate_key().decode(),
        }
    )
    resolved = Path(application.config["UPLOAD_FOLDER"]).resolve()
    assert resolved == upload_dir.resolve()
    assert PROJECT_ROOT.resolve() not in resolved.parents
    yield application
    assert _project_upload_snapshot() == before_uploads


@pytest.fixture
def officer_client(officer_app):
    return officer_app.test_client()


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
    if token_path is None:
        token_path = path.removesuffix("/status").removesuffix("/notes")
    payload = dict(data)
    payload["csrf_token"] = _csrf(client, token_path)
    return client.post(path, data=payload)


def _login(client, email, password=VALID_PASSWORD):
    response = _post(client, "/login", {"email": email, "password": password})
    assert response.status_code == 302
    return response


def _user(external_id, email, role, active=True):
    user = User(
        external_id=external_id,
        name=role.title() + " User",
        email=email,
        course="Computing",
        role=role,
        active=active,
    )
    user.set_password(OFFICER_PASSWORD if role == "officer" else VALID_PASSWORD)
    return user


def _case(student_id, officer_id=None, status="New", description=DESCRIPTION, category="Academic"):
    return Case(
        student_id=student_id,
        category=category,
        description=description,
        status=status,
        assigned_officer_id=officer_id,
    )


def _rows(app, model):
    with app.app_context():
        return db.session.scalars(select(model).order_by(model.id)).all()


def _case_row(app, reference):
    with app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == reference))
        return {
            "id": case.id,
            "reference": case.reference,
            "student_id": case.student_id,
            "officer_id": case.assigned_officer_id,
            "category": case.category,
            "description": case.description,
            "status": case.status,
            "updated_at": case.updated_at,
        }


def _seed_assignment(app):
    with app.app_context():
        student = _user("STU-1", "ada@uni.ac.uk", "student")
        officer = _user("OFF-1", "officer@uni.ac.uk", "officer")
        other = _user("OFF-2", "other-officer@uni.ac.uk", "officer")
        admin = _user("ADM-1", "admin@uni.ac.uk", "admin")
        db.session.add_all([student, officer, other, admin])
        db.session.flush()
        own = _case(student.id, officer.id, status="New", description=DESCRIPTION)
        progress = _case(
            student.id,
            officer.id,
            status="In Progress",
            description="The second assigned request needs a status check.",
            category="Financial",
        )
        unassigned = _case(
            student.id,
            None,
            description="This unassigned request must stay hidden from officers.",
        )
        foreign = _case(
            student.id,
            other.id,
            description="This request belongs to a different officer.",
            category="Wellbeing",
        )
        db.session.add_all([own, progress, unassigned, foreign])
        db.session.commit()
        return {
            "own": own.reference,
            "progress": progress.reference,
            "unassigned": unassigned.reference,
            "foreign": foreign.reference,
            "own_id": own.id,
            "description": own.description,
        }


def test_anonymous_officer_requests_redirect_to_login(officer_client):
    assert officer_client.get("/dashboard/officer").status_code == 302
    assert "/login" in officer_client.get("/dashboard/officer").headers["Location"]
    assert officer_client.get("/officer/cases").headers["Location"].find("/login") != -1
    token = _csrf(officer_client, "/login")
    posted = officer_client.post(
        "/officer/cases/abcdefabcdefabcd/status",
        data={"csrf_token": token, "status": "Closed"},
    )
    noted = officer_client.post(
        "/officer/cases/abcdefabcdefabcd/notes",
        data={"csrf_token": token, "body": NOTE_TEXT},
    )
    download = officer_client.get("/officer/cases/abcdefabcdefabcd/evidence/file.pdf")
    assert posted.status_code == noted.status_code == download.status_code == 302
    assert "/login" in posted.headers["Location"]
    assert "/login" in download.headers["Location"]


def test_students_and_administrators_are_rejected(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    for email, password, home in (
        ("ada@uni.ac.uk", VALID_PASSWORD, "/dashboard/student"),
        ("admin@uni.ac.uk", VALID_PASSWORD, "/dashboard/admin"),
    ):
        client = officer_app.test_client()
        _login(client, email, password)
        token = _csrf(client, home)
        paths = (
            "/dashboard/officer",
            "/officer/cases",
            f"/officer/cases/{refs['own']}",
            f"/officer/cases/{refs['own']}/evidence/abcdefabcdefabcdefabcdefabcdefab.pdf",
        )
        for path in paths:
            assert client.get(path).status_code == 403
        status = client.post(
            f"/officer/cases/{refs['own']}/status",
            data={"csrf_token": token, "status": "Closed"},
        )
        note = client.post(
            f"/officer/cases/{refs['own']}/notes",
            data={"csrf_token": token, "body": NOTE_TEXT},
        )
        assert status.status_code == note.status_code == 403
    assert _case_row(officer_app, refs["own"])["status"] == "New"
    assert _rows(officer_app, Note) == []


def test_assigned_officer_sees_only_assigned_cases(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    dashboard = officer_client.get("/dashboard/officer")
    listing = officer_client.get("/officer/cases")
    assert dashboard.status_code == listing.status_code == 200
    for page in (dashboard, listing):
        assert refs["own"].encode() in page.data
        assert refs["progress"].encode() in page.data
        assert refs["unassigned"].encode() not in page.data
        assert refs["foreign"].encode() not in page.data
        assert b"unassigned request must stay hidden" not in page.data
        assert b"different officer" not in page.data
    assert b"View assigned cases" in dashboard.data
    assert b">2<" in dashboard.data or b">2</dd>" in dashboard.data
    text = dashboard.get_data(as_text=True)
    assert ">New</dt>" in text and ">1</dd>" in text
    assert "In Progress" in text
    detail = officer_client.get(f"/officer/cases/{refs['own']}")
    assert detail.status_code == 200
    assert DESCRIPTION.encode() in detail.data
    assert b"Internal notes" in detail.data
    assert b"multipart/form-data" not in detail.data


def test_other_officers_case_and_internal_ids_are_hidden(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    foreign = officer_client.get(f"/officer/cases/{refs['foreign']}")
    by_id = officer_client.get(f"/officer/cases/{refs['own_id']}")
    assert foreign.status_code == by_id.status_code == 404
    for response in (foreign, by_id):
        assert b"Page not available" in response.data
        assert DESCRIPTION.encode() not in response.data
    other = officer_app.test_client()
    _login(other, "other-officer@uni.ac.uk", OFFICER_PASSWORD)
    stolen = other.get(f"/officer/cases/{refs['own']}")
    assert stolen.status_code == 404
    assert DESCRIPTION.encode() not in stolen.data


def test_all_digit_public_reference_is_not_a_database_id(officer_app, officer_client):
    init_db(officer_app)
    with officer_app.app_context():
        student = _user("STU-9", "ada@uni.ac.uk", "student")
        officer = _user("OFF-9", "officer@uni.ac.uk", "officer")
        db.session.add_all([student, officer])
        db.session.flush()
        case = _case(student.id, officer.id, description=DESCRIPTION)
        case.reference = "1234567890123456"
        db.session.add(case)
        db.session.commit()
        numeric_id = case.id
    assert str(numeric_id) != "1234567890123456"
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    found = officer_client.get("/officer/cases/1234567890123456")
    missed = officer_client.get(f"/officer/cases/{numeric_id}")
    assert found.status_code == 200
    assert DESCRIPTION.encode() in found.data
    assert missed.status_code == 404


def test_valid_status_update_changes_timestamp_and_ignores_forged_fields(
    officer_app, officer_client
):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    past = datetime(2020, 1, 1, tzinfo=timezone.utc)
    with officer_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == refs["own"]))
        case.updated_at = past
        db.session.commit()
        officer_id = case.assigned_officer_id
        student_id = case.student_id
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    response = _post(
        officer_client,
        f"/officer/cases/{refs['own']}/status",
        {
            "status": "Awaiting Student",
            "student_id": "999",
            "assigned_officer_id": "999",
            "category": "Other",
            "description": "Forged description that must not be stored.",
            "reference": "ffffffffffffffff",
        },
    )
    assert response.status_code == 302
    stored = _case_row(officer_app, refs["own"])
    assert stored["status"] == "Awaiting Student"
    assert stored["student_id"] == student_id
    assert stored["officer_id"] == officer_id
    assert stored["category"] == "Academic"
    assert stored["description"] == DESCRIPTION
    assert stored["reference"] == refs["own"]
    updated = stored["updated_at"]
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    assert updated > past
    with officer_app.app_context():
        log = db.session.scalar(select(AuditLog).where(AuditLog.action == "status_updated"))
        assert log.record_type == "case"
        assert log.record_id == refs["own"]
        assert log.details == "New -> Awaiting Student"
        assert DESCRIPTION not in log.details


def test_invalid_status_and_missing_csrf_are_rejected(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    invalid = _post(
        officer_client,
        f"/officer/cases/{refs['own']}/status",
        {"status": "Resolved"},
    )
    missing = officer_client.post(
        f"/officer/cases/{refs['own']}/status",
        data={"status": "Closed"},
    )
    assert invalid.status_code == missing.status_code == 400
    assert _case_row(officer_app, refs["own"])["status"] == "New"
    with officer_app.app_context():
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "status_updated")) is None


def test_note_is_encrypted_and_hidden_from_the_student(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    past = datetime(2020, 1, 1, tzinfo=timezone.utc)
    with officer_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == refs["own"]))
        case.updated_at = past
        db.session.commit()
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    script = "<script>alert(1)</script>"
    created = _post(
        officer_client,
        f"/officer/cases/{refs['own']}/notes",
        {"body": "  " + NOTE_TEXT + " " + script + "  "},
    )
    assert created.status_code == 302
    with officer_app.app_context():
        note = db.session.scalar(select(Note))
        assert note.author_id is not None
        assert NOTE_TEXT not in note.body
        assert script not in note.body
        assert note.body.startswith("gAAAA")
        ciphertext = note.body
        log = db.session.scalar(select(AuditLog).where(AuditLog.action == "note_created"))
        assert log.record_type == "note"
        assert log.record_id == str(note.id)
        assert log.details == ""
        assert NOTE_TEXT not in log.details
        assert ciphertext not in log.details
    stored = _case_row(officer_app, refs["own"])
    updated = stored["updated_at"]
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    assert updated > past
    page = officer_client.get(f"/officer/cases/{refs['own']}")
    assert NOTE_TEXT.encode() in page.data
    assert b"<script>alert(1)</script>" not in page.data
    assert b"&lt;script&gt;" in page.data
    assert ciphertext.encode() not in page.data
    student = officer_app.test_client()
    _login(student, "ada@uni.ac.uk", VALID_PASSWORD)
    student_page = student.get(f"/cases/{refs['own']}")
    assert student_page.status_code == 200
    assert NOTE_TEXT.encode() not in student_page.data
    assert ciphertext.encode() not in student_page.data
    assert b"Internal notes" not in student_page.data
    assert b"This note could not be read" not in student_page.data


def test_missing_and_invalid_keys_store_nothing(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    officer_app.config["NOTES_FERNET_KEY"] = None
    missing = _post(
        officer_client,
        f"/officer/cases/{refs['own']}/notes",
        {"body": NOTE_TEXT},
    )
    officer_app.config["NOTES_FERNET_KEY"] = "not-a-valid-fernet-key"
    invalid = _post(
        officer_client,
        f"/officer/cases/{refs['own']}/notes",
        {"body": NOTE_TEXT},
    )
    assert missing.status_code == invalid.status_code == 400
    for response in (missing, invalid):
        assert b"valid encryption key" in response.data
        assert b"Traceback" not in response.data
        assert b"InvalidToken" not in response.data
    assert _rows(officer_app, Note) == []
    listed = officer_client.get("/officer/cases")
    assert listed.status_code == 200


def test_wrong_key_hides_old_notes_and_shows_new_ones(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    assert _post(
        officer_client,
        f"/officer/cases/{refs['own']}/notes",
        {"body": "Older confidential note."},
    ).status_code == 302
    with officer_app.app_context():
        old_cipher = db.session.scalar(select(Note.body))
    officer_app.config["NOTES_FERNET_KEY"] = Fernet.generate_key().decode()
    assert _post(
        officer_client,
        f"/officer/cases/{refs['own']}/notes",
        {"body": "Newer readable note."},
    ).status_code == 302
    page = officer_client.get(f"/officer/cases/{refs['own']}")
    assert b"This note could not be read." in page.data
    assert b"Older confidential note." not in page.data
    assert old_cipher.encode() not in page.data
    assert b"Newer readable note." in page.data
    assert b"Traceback" not in page.data


def test_assigned_officer_can_download_evidence_and_student_route_stays_closed(
    officer_app, officer_client
):
    init_db(officer_app)
    with officer_app.app_context():
        student = _user("STU-1", "ada@uni.ac.uk", "student")
        officer = _user("OFF-1", "officer@uni.ac.uk", "officer")
        other = _user("OFF-2", "other-officer@uni.ac.uk", "officer")
        db.session.add_all([student, officer, other])
        db.session.commit()
    student_client = officer_app.test_client()
    _login(student_client, "ada@uni.ac.uk", VALID_PASSWORD)
    created = _post(
        student_client,
        "/cases/new",
        {"category": "Academic", "description": DESCRIPTION},
    )
    reference = urlparse(created.headers["Location"]).path.rsplit("/", 1)[-1]
    token = _csrf(student_client, f"/cases/{reference}")
    uploaded = student_client.post(
        f"/cases/{reference}/evidence",
        data={"csrf_token": token, "evidence": (BytesIO(PDF), "letter.pdf")},
    )
    assert uploaded.status_code == 302
    with officer_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == reference))
        officer_row = db.session.scalar(select(User).where(User.email == "officer@uni.ac.uk"))
        case.assigned_officer_id = officer_row.id
        stored_name = db.session.scalar(select(Evidence.stored_name))
        case_pk = case.id
        other_case = _case(case.student_id, officer_row.id, description="Second assigned case.")
        db.session.add(other_case)
        db.session.commit()
        other_reference = other_case.reference
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    download = officer_client.get(f"/officer/cases/{reference}/evidence/{stored_name}")
    assert download.status_code == 200
    assert download.data == PDF
    assert download.mimetype == "application/pdf"
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert "private" in download.headers["Cache-Control"]
    assert "no-store" in download.headers["Cache-Control"]
    assert download.headers["Content-Disposition"].startswith("attachment")
    crossed = officer_client.get(f"/officer/cases/{other_reference}/evidence/{stored_name}")
    assert crossed.status_code == 404
    assert crossed.data != PDF
    student_route = officer_client.get(f"/cases/{reference}/evidence/{stored_name}")
    assert student_route.status_code == 403
    assert student_route.data != PDF
    stranger = officer_app.test_client()
    _login(stranger, "other-officer@uni.ac.uk", OFFICER_PASSWORD)
    denied = stranger.get(f"/officer/cases/{reference}/evidence/{stored_name}")
    by_id = stranger.get(f"/officer/cases/{case_pk}/evidence/{stored_name}")
    assert denied.status_code == by_id.status_code == 404
    assert denied.data != PDF


def test_failed_commit_rolls_back_status_and_note(officer_app, officer_client, monkeypatch):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    status_token = _csrf(officer_client, f"/officer/cases/{refs['own']}")

    def fail_commit(self):
        raise RuntimeError("database commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    status = officer_client.post(
        f"/officer/cases/{refs['own']}/status",
        data={"csrf_token": status_token, "status": "Closed"},
    )
    monkeypatch.undo()
    assert status.status_code == 400
    assert b"database commit failed" not in status.data
    assert _case_row(officer_app, refs["own"])["status"] == "New"
    note_token = _csrf(officer_client, f"/officer/cases/{refs['own']}")
    monkeypatch.setattr(Session, "commit", fail_commit)
    note = officer_client.post(
        f"/officer/cases/{refs['own']}/notes",
        data={"csrf_token": note_token, "body": NOTE_TEXT},
    )
    monkeypatch.undo()
    assert note.status_code == 400
    assert b"database commit failed" not in note.data
    assert _rows(officer_app, Note) == []
    with officer_app.app_context():
        actions = db.session.scalars(select(AuditLog.action)).all()
        assert "status_updated" not in actions
        assert "note_created" not in actions


def _passwords(monkeypatch, password=OFFICER_PASSWORD):
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": password)


def test_cli_creates_an_officer_without_printing_the_password(officer_app, monkeypatch):
    init_db(officer_app)
    _passwords(monkeypatch)
    runner = officer_app.test_cli_runner()
    created = runner.invoke(args=["create-officer", "Ada Officer", " Officer@Uni.ac.uk "])
    assert created.exit_code == 0
    assert OFFICER_PASSWORD not in created.output
    assert "scrypt:" not in created.output
    assert "pbkdf2:" not in created.output
    with officer_app.app_context():
        officer = db.session.scalar(select(User).where(User.email == "officer@uni.ac.uk"))
        assert officer.role == "officer"
        assert officer.external_id.startswith("O-")
        assert officer.check_password(OFFICER_PASSWORD)
        assert officer.password_hash not in created.output
    duplicate = runner.invoke(args=["create-officer", "Ada Officer", "officer@uni.ac.uk"])
    assert duplicate.exit_code != 0
    assert OFFICER_PASSWORD not in duplicate.output
    with officer_app.app_context():
        assert len(db.session.scalars(select(User).where(User.role == "officer")).all()) == 1
    web = officer_app.test_client()
    assert web.get("/create-officer").status_code == 404
    assert web.post("/create-officer").status_code == 404


def test_cli_assigns_only_an_unassigned_case_to_an_active_officer(officer_app, monkeypatch):
    init_db(officer_app)
    _passwords(monkeypatch)
    runner = officer_app.test_cli_runner()
    assert runner.invoke(args=["create-officer", "Ada Officer", "officer@uni.ac.uk"]).exit_code == 0
    with officer_app.app_context():
        student = _user("STU-1", "ada@uni.ac.uk", "student")
        inactive = _user("OFF-0", "inactive@uni.ac.uk", "officer", active=False)
        db.session.add_all([student, inactive])
        db.session.flush()
        case = _case(student.id, None, description=DESCRIPTION)
        free = _case(student.id, None, description="Waiting for an active officer.")
        taken = _case(student.id, inactive.id, description="Already assigned.")
        db.session.add_all([case, free, taken])
        db.session.commit()
        reference = case.reference
        free_reference = free.reference
        taken_reference = taken.reference
        officer_external_id = db.session.scalar(
            select(User.external_id).where(User.email == "officer@uni.ac.uk")
        )
    assigned = runner.invoke(args=["assign-case", reference, "OFFICER@uni.ac.uk"])
    assert assigned.exit_code == 0
    assert OFFICER_PASSWORD not in assigned.output
    assert DESCRIPTION not in assigned.output
    with officer_app.app_context():
        stored = db.session.scalar(select(Case).where(Case.reference == reference))
        officer = db.session.scalar(select(User).where(User.email == "officer@uni.ac.uk"))
        assert stored.assigned_officer_id == officer.id
        log = db.session.scalar(select(AuditLog).where(AuditLog.action == "case_assigned"))
        assert log.record_id == reference
        assert log.user_id is None
        assert log.details == f"officer {officer_external_id}"
        assert DESCRIPTION not in log.details
        assert OFFICER_PASSWORD not in log.details
    again = runner.invoke(args=["assign-case", reference, "officer@uni.ac.uk"])
    assert again.exit_code != 0
    assert "already assigned" in again.output.lower()
    inactive_try = runner.invoke(args=["assign-case", free_reference, "inactive@uni.ac.uk"])
    assert inactive_try.exit_code != 0
    still_taken = runner.invoke(args=["assign-case", taken_reference, "officer@uni.ac.uk"])
    assert still_taken.exit_code != 0
    assert "already assigned" in still_taken.output.lower()
    student_try = runner.invoke(args=["assign-case", free_reference, "ada@uni.ac.uk"])
    assert student_try.exit_code != 0
    assert "active officer" in student_try.output.lower()
    missing = runner.invoke(args=["assign-case", "1234567890123456", "officer@uni.ac.uk"])
    assert missing.exit_code != 0
    by_id = runner.invoke(args=["assign-case", "1", "officer@uni.ac.uk"])
    assert by_id.exit_code != 0
    with officer_app.app_context():
        stored = db.session.scalar(select(Case).where(Case.reference == reference))
        untouched = db.session.scalar(select(Case).where(Case.reference == free_reference))
        taken_case = db.session.scalar(select(Case).where(Case.reference == taken_reference))
        inactive = db.session.scalar(select(User).where(User.email == "inactive@uni.ac.uk"))
        audits = db.session.scalars(
            select(AuditLog).where(AuditLog.action == "case_assigned")
        ).all()
        assert stored.assigned_officer_id == officer.id
        assert untouched.assigned_officer_id is None
        assert taken_case.assigned_officer_id == inactive.id
        assert [item.record_id for item in audits] == [reference]


def test_note_post_without_csrf_saves_nothing(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    response = officer_client.post(
        f"/officer/cases/{refs['own']}/notes",
        data={"body": NOTE_TEXT},
    )
    assert response.status_code == 400
    assert _rows(officer_app, Note) == []
    with officer_app.app_context():
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "note_created")) is None


def test_empty_and_too_long_notes_are_rejected(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    empty = _post(
        officer_client,
        f"/officer/cases/{refs['own']}/notes",
        {"body": " \n\t "},
    )
    too_long = _post(
        officer_client,
        f"/officer/cases/{refs['own']}/notes",
        {"body": "n" * 4001},
    )
    assert empty.status_code == too_long.status_code == 400
    assert b"Enter an internal note." in empty.data
    assert b"4000" in too_long.data
    assert _rows(officer_app, Note) == []


def test_reading_a_case_does_not_change_updated_at(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    before = _case_row(officer_app, refs["own"])["updated_at"]
    _login(officer_client, "officer@uni.ac.uk", OFFICER_PASSWORD)
    response = officer_client.get(f"/officer/cases/{refs['own']}")
    assert response.status_code == 200
    assert _case_row(officer_app, refs["own"])["updated_at"] == before
    assert _case_row(officer_app, refs["own"])["status"] == "New"


def test_other_officer_posts_do_not_change_the_case(officer_app, officer_client):
    init_db(officer_app)
    refs = _seed_assignment(officer_app)
    before = _case_row(officer_app, refs["own"])
    other = officer_app.test_client()
    _login(other, "other-officer@uni.ac.uk", OFFICER_PASSWORD)
    token = _csrf(other, "/dashboard/officer")
    status = other.post(
        f"/officer/cases/{refs['own']}/status",
        data={"csrf_token": token, "status": "Closed"},
    )
    note = other.post(
        f"/officer/cases/{refs['own']}/notes",
        data={"csrf_token": token, "body": NOTE_TEXT},
    )
    assert status.status_code == note.status_code == 404
    assert b"Page not available" in status.data
    assert b"Page not available" in note.data
    assert DESCRIPTION.encode() not in status.data
    assert NOTE_TEXT.encode() not in note.data
    stored = _case_row(officer_app, refs["own"])
    assert stored["status"] == before["status"] == "New"
    assert stored["officer_id"] == before["officer_id"]
    assert stored["updated_at"] == before["updated_at"]
    assert _rows(officer_app, Note) == []


def test_cli_rejects_weak_and_mismatched_passwords(officer_app, monkeypatch):
    init_db(officer_app)
    runner = officer_app.test_cli_runner()
    weak = "lowercase-only"
    _passwords(monkeypatch, weak)
    rejected = runner.invoke(args=["create-officer", "Ada Officer", "weak@uni.ac.uk"])
    assert rejected.exit_code != 0
    assert weak not in rejected.output
    assert "scrypt:" not in rejected.output
    answers = iter((OFFICER_PASSWORD, "Different-pass-2!"))
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(answers))
    mismatched = runner.invoke(args=["create-officer", "Ada Officer", "mismatch@uni.ac.uk"])
    assert mismatched.exit_code != 0
    assert "match" in mismatched.output.lower()
    assert OFFICER_PASSWORD not in mismatched.output
    assert "Different-pass-2!" not in mismatched.output
    with officer_app.app_context():
        assert db.session.scalars(select(User)).all() == []


def test_competing_assignment_cannot_replace_the_first_officer(tmp_path, monkeypatch):
    import sqlite3

    before_uploads = _project_upload_snapshot()
    database = tmp_path / "race.db"
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + database.as_posix(),
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
            "SQLALCHEMY_ENGINE_OPTIONS": {"connect_args": {"timeout": 0.2}},
        }
    )
    init_db(application)
    _passwords(monkeypatch)
    runner = application.test_cli_runner()
    assert runner.invoke(args=["create-officer", "First Officer", "first@uni.ac.uk"]).exit_code == 0
    assert runner.invoke(args=["create-officer", "Second Officer", "second@uni.ac.uk"]).exit_code == 0
    with application.app_context():
        student = _user("STU-1", "ada@uni.ac.uk", "student")
        db.session.add(student)
        db.session.flush()
        case = _case(student.id, None, description=DESCRIPTION)
        other = _case(student.id, None, description="This other request must stay unassigned.")
        db.session.add_all([case, other])
        db.session.commit()
        reference = case.reference
        other_reference = other.reference
        first_id = db.session.scalar(select(User.id).where(User.email == "first@uni.ac.uk"))
        second_id = db.session.scalar(select(User.id).where(User.email == "second@uni.ac.uk"))
        db.session.remove()
    holder = sqlite3.connect(database, timeout=0.2)
    holder.execute("BEGIN IMMEDIATE")
    holder.execute(
        "UPDATE cases SET assigned_officer_id = ? WHERE reference = ? AND assigned_officer_id IS NULL",
        (first_id, reference),
    )
    competing = runner.invoke(args=["assign-case", reference, "second@uni.ac.uk"])
    assert competing.exit_code != 0
    assert "locked" not in competing.output.lower()
    assert "sqlite" not in competing.output.lower()
    assert "traceback" not in competing.output.lower()
    holder.commit()
    holder.close()
    repeat = runner.invoke(args=["assign-case", reference, "second@uni.ac.uk"])
    assert repeat.exit_code != 0
    assert "already assigned" in repeat.output.lower()
    with application.app_context():
        stored = db.session.scalar(select(Case).where(Case.reference == reference))
        untouched = db.session.scalar(select(Case).where(Case.reference == other_reference))
        audits = db.session.scalars(select(AuditLog).where(AuditLog.action == "case_assigned")).all()
        assert stored.assigned_officer_id == first_id
        assert stored.assigned_officer_id != second_id
        assert untouched.assigned_officer_id is None
        assert audits == []
    assert _project_upload_snapshot() == before_uploads
