import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import create_app, init_db
from app.extensions import db
from app.models import STATUSES, AuditLog, Case, Evidence, Message, Note, User

VALID_PASSWORD = "Student-pass-1!"
OFFICER_PASSWORD = "Officer-pass-1!"
ADMIN_PASSWORD = "Admin-pass-1!"
DESCRIPTION = "SECRET-CASE-DESCRIPTION"
NOTE_BODY = "SECRET-NOTE-BODY"
MESSAGE_BODY = "SECRET-MESSAGE-BODY"
EVIDENCE_NAME = "SECRET-EVIDENCE-NAME.pdf"
HASH_MARKER = "HASH-MARKER-NOT-IN-HTML"
IP_ADDRESS = "203.0.113.44"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_UPLOADS = PROJECT_ROOT / "uploads"
OFFICER_A = "O-" + "a" * 16
OFFICER_B = "O-" + "b" * 16
INACTIVE_OFFICER = "O-" + "c" * 16
STUDENT_ID = "S-" + "d" * 16
ADMIN_ID = "A-" + "e" * 16


def _users_table(page):
    start = page.find(b"<table")
    end = page.find(b"</table>")
    assert start != -1 and end != -1
    return page[start:end]

GET_ROUTES = (
    "/dashboard/admin",
    "/admin/users",
    "/admin/cases",
    "/admin/cases/abcdefabcdefabcd/assignment",
    "/admin/audit",
)
POST_ROUTES = (
    ("/admin/officers", {"name": "New Officer", "email": "new-officer@uni.ac.uk", "password": OFFICER_PASSWORD, "confirm_password": OFFICER_PASSWORD}),
    ("/admin/officers/" + OFFICER_A + "/active", {"active": "inactive"}),
    ("/admin/cases/abcdefabcdefabcd/assignment", {"officer_external_id": OFFICER_A, "expected_officer_external_id": ""}),
)


def _project_upload_snapshot():
    if not PROJECT_UPLOADS.exists():
        return None
    snapshot = {}
    for path in PROJECT_UPLOADS.rglob("*"):
        if path.is_file():
            snapshot[path.relative_to(PROJECT_UPLOADS).as_posix()] = path.stat().st_size
    return snapshot


@pytest.fixture
def admin_app(tmp_path):
    before_uploads = _project_upload_snapshot()
    upload_dir = tmp_path / "uploads"
    notes_key = Fernet.generate_key().decode()
    messages_key = Fernet.generate_key().decode()
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + (tmp_path / "admin.db").as_posix(),
            "UPLOAD_FOLDER": str(upload_dir),
            "NOTES_FERNET_KEY": notes_key,
            "MESSAGES_FERNET_KEY": messages_key,
        }
    )
    application.config["TEST_NOTES_KEY"] = notes_key
    application.config["TEST_MESSAGES_KEY"] = messages_key
    resolved = Path(application.config["UPLOAD_FOLDER"]).resolve()
    assert resolved == upload_dir.resolve()
    assert PROJECT_ROOT.resolve() not in resolved.parents
    yield application
    assert _project_upload_snapshot() == before_uploads


@pytest.fixture
def admin_client(admin_app):
    return admin_app.test_client()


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
    payload["csrf_token"] = _csrf(client, token_path or "/dashboard/admin")
    return client.post(path, data=payload)


def _login(client, email, password):
    response = _post(client, "/login", {"email": email, "password": password}, token_path="/login")
    assert response.status_code == 302
    return response


def _user(external_id, email, role, name, active=True, password=VALID_PASSWORD):
    user = User(
        external_id=external_id,
        name=name,
        email=email,
        course="Computing" if role == "student" else None,
        role=role,
        active=active,
    )
    user.set_password(password)
    return user


def _seed(app):
    with app.app_context():
        admin = _user(ADMIN_ID, "admin@uni.ac.uk", "admin", "Ada Admin", password=ADMIN_PASSWORD)
        student = _user(STUDENT_ID, "ada@uni.ac.uk", "student", "Ada Student")
        officer_a = _user(OFFICER_A, "officer-a@uni.ac.uk", "officer", "Officer A", password=OFFICER_PASSWORD)
        officer_b = _user(OFFICER_B, "officer-b@uni.ac.uk", "officer", "Officer B", password=OFFICER_PASSWORD)
        inactive = _user(
            INACTIVE_OFFICER,
            "inactive@uni.ac.uk",
            "officer",
            "Inactive Officer",
            active=False,
            password=OFFICER_PASSWORD,
        )
        db.session.add_all([admin, student, officer_a, officer_b, inactive])
        db.session.flush()
        unassigned = Case(
            student_id=student.id,
            category="Academic",
            description=DESCRIPTION,
            status="New",
        )
        assigned = Case(
            student_id=student.id,
            category="Financial",
            description=DESCRIPTION,
            status="In Progress",
            assigned_officer_id=officer_a.id,
        )
        closed = Case(
            student_id=student.id,
            category="Wellbeing",
            description=DESCRIPTION,
            status="Closed",
            assigned_officer_id=inactive.id,
        )
        waiting = Case(
            student_id=student.id,
            category="Disability",
            description=DESCRIPTION,
            status="Awaiting Student",
        )
        db.session.add_all([unassigned, assigned, closed, waiting])
        db.session.flush()
        db.session.add(
            Note(case_id=unassigned.id, author_id=officer_a.id, body=NOTE_BODY)
        )
        db.session.add(
            Message(case_id=unassigned.id, sender_id=student.id, body=MESSAGE_BODY)
        )
        db.session.add(
            Evidence(
                case_id=unassigned.id,
                stored_name="a" * 32 + ".pdf",
                original_name=EVIDENCE_NAME,
                size_bytes=12,
                uploaded_by_id=student.id,
            )
        )
        db.session.add(
            AuditLog(
                user_id=None,
                action="case_created",
                record_type="case",
                record_id=unassigned.reference,
                ip_address=IP_ADDRESS,
                details="Academic",
            )
        )
        db.session.commit()
        return {
            "unassigned": unassigned.reference,
            "assigned": assigned.reference,
            "closed": closed.reference,
            "waiting": waiting.reference,
            "officer_a_id": officer_a.id,
            "inactive_id": inactive.id,
        }


def _fact(html, label):
    match = re.search(rf"<dt>{label}</dt>\s*<dd>(\d+)</dd>", html)
    assert match, label
    return int(match.group(1))


def _case(app, reference):
    with app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == reference))
        return {
            "status": case.status,
            "officer_id": case.assigned_officer_id,
            "updated_at": case.updated_at,
        }


@pytest.mark.parametrize("path", GET_ROUTES)
def test_anonymous_admin_pages_redirect_to_login(admin_client, path):
    response = admin_client.get(path)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("path,data", POST_ROUTES)
def test_anonymous_admin_posts_redirect_to_login(admin_client, path, data):
    response = _post(admin_client, path, data, token_path="/login")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("email,password,home", (
    ("ada@uni.ac.uk", VALID_PASSWORD, "/dashboard/student"),
    ("officer-a@uni.ac.uk", OFFICER_PASSWORD, "/dashboard/officer"),
))
def test_students_and_officers_receive_403(admin_app, email, password, home):
    init_db(admin_app)
    _seed(admin_app)
    client = admin_app.test_client()
    _login(client, email, password)
    for path in GET_ROUTES:
        assert client.get(path).status_code == 403
    token = _csrf(client, home)
    for path, data in POST_ROUTES:
        response = client.post(path, data={**data, "csrf_token": token})
        assert response.status_code == 403


def test_dashboard_statistics_and_safe_metadata(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    page = admin_client.get("/dashboard/admin")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert _fact(html, "Students") == 1
    assert _fact(html, "Active officers") == 2
    assert _fact(html, "Cases") == 4
    assert _fact(html, "Unassigned") == 2
    for status in STATUSES:
        expected = {"New": 1, "In Progress": 1, "Awaiting Student": 1, "Closed": 1}[status]
        assert _fact(html, status) == expected
    assert refs["assigned"].encode() in page.data
    assert DESCRIPTION.encode() not in page.data
    assert NOTE_BODY.encode() not in page.data
    assert MESSAGE_BODY.encode() not in page.data
    assert EVIDENCE_NAME.encode() not in page.data


def test_user_list_filters_pagination_and_hides_secrets(admin_app, admin_client):
    init_db(admin_app)
    _seed(admin_app)
    started = datetime(2024, 1, 1, tzinfo=timezone.utc)
    with admin_app.app_context():
        for number in range(25):
            db.session.add(
                User(
                    external_id=f"S-{number:016x}",
                    name=f"Paged Student {number}",
                    email=f"paged-{number}@uni.ac.uk",
                    course="Computing",
                    role="student",
                    active=True,
                    password_hash=HASH_MARKER,
                    created_at=started + timedelta(minutes=number),
                )
            )
        db.session.commit()
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    first = admin_client.get("/admin/users")
    assert first.status_code == 200
    assert b"Ada Admin" in first.data
    assert b"admin@uni.ac.uk" in first.data
    assert HASH_MARKER.encode() not in first.data
    assert ADMIN_PASSWORD.encode() not in first.data
    assert admin_app.config["TEST_NOTES_KEY"].encode() not in first.data
    assert admin_app.config["TEST_MESSAGES_KEY"].encode() not in first.data
    assert b"Next" in first.data
    second = admin_client.get("/admin/users?page=2")
    assert second.status_code == 200
    assert b"Paged Student 0" in second.data
    assert b"Ada Admin" not in _users_table(second.data)
    officers = admin_client.get("/admin/users?role=officer")
    assert b"Officer A" in officers.data
    officer_rows = _users_table(officers.data)
    assert b"Ada Student" not in officer_rows
    assert b"Ada Admin" not in officer_rows
    assert admin_client.get("/admin/users?role=no-such-role").status_code == 400
    assert admin_client.get("/admin/users?page=0").status_code == 400
    assert admin_client.get("/admin/users?page=nope").status_code == 400
    assert admin_client.get("/admin/users?page=10001").status_code == 400


def test_officer_creation_hashes_password_and_ignores_forged_fields(admin_app, admin_client):
    init_db(admin_app)
    _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    created = _post(
        admin_client,
        "/admin/officers",
        {
            "name": "  New Officer  ",
            "email": " New.Officer@Uni.ac.uk ",
            "password": OFFICER_PASSWORD,
            "confirm_password": OFFICER_PASSWORD,
            "role": "admin",
            "active": "false",
            "id": "999",
            "external_id": "A-ffffffffffffffff",
        },
    )
    assert created.status_code == 302
    with admin_app.app_context():
        officer = db.session.scalar(select(User).where(User.email == "new.officer@uni.ac.uk"))
        assert officer.role == "officer"
        assert officer.active is True
        assert officer.external_id.startswith("O-")
        assert officer.external_id != "A-ffffffffffffffff"
        assert officer.id != 999
        assert officer.check_password(OFFICER_PASSWORD)
        assert OFFICER_PASSWORD not in officer.password_hash
        log = db.session.scalar(select(AuditLog).where(AuditLog.action == "officer_created"))
        assert log.record_type == "user"
        assert log.record_id == officer.external_id
        assert log.details == ""
        assert OFFICER_PASSWORD not in log.details
    page = admin_client.get("/admin/users")
    assert officer.password_hash.encode() not in page.data
    assert OFFICER_PASSWORD.encode() not in page.data


def test_weak_duplicate_and_missing_csrf_do_not_create_officers(admin_app, admin_client):
    init_db(admin_app)
    _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    weak_password = "alllowercase1!"
    weak = _post(
        admin_client,
        "/admin/officers",
        {
            "name": "Weak Officer",
            "email": "weak@uni.ac.uk",
            "password": weak_password,
            "confirm_password": weak_password,
        },
    )
    assert weak.status_code == 400
    assert weak_password.encode() not in weak.data
    duplicate = _post(
        admin_client,
        "/admin/officers",
        {
            "name": "Duplicate",
            "email": "officer-a@uni.ac.uk",
            "password": OFFICER_PASSWORD,
            "confirm_password": OFFICER_PASSWORD,
        },
    )
    assert duplicate.status_code == 400
    missing = admin_client.post(
        "/admin/officers",
        data={
            "name": "Missing Token",
            "email": "missing-token@uni.ac.uk",
            "password": OFFICER_PASSWORD,
            "confirm_password": OFFICER_PASSWORD,
        },
    )
    assert missing.status_code == 400
    with admin_app.app_context():
        emails = set(db.session.scalars(select(User.email)).all())
        assert "weak@uni.ac.uk" not in emails
        assert "missing-token@uni.ac.uk" not in emails
        assert "officer-a@uni.ac.uk" in emails


def test_officer_activation_and_deactivation(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    officer = admin_app.test_client()
    _login(officer, "officer-b@uni.ac.uk", OFFICER_PASSWORD)
    assert officer.get("/dashboard/officer").status_code == 200
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    deactivated = _post(
        admin_client,
        f"/admin/officers/{OFFICER_B}/active",
        {"active": "inactive"},
    )
    assert deactivated.status_code == 302
    assert officer.get("/dashboard/officer").status_code == 302
    assert "/login" in officer.get("/officer/cases").headers["Location"]
    with admin_app.app_context():
        stored = db.session.scalar(select(User).where(User.external_id == OFFICER_B))
        assert stored.active is False
        log = db.session.scalar(select(AuditLog).where(AuditLog.action == "officer_deactivated"))
        assert log.record_id == OFFICER_B
        assert log.details == ""
        assigned = db.session.scalar(select(Case).where(Case.reference == refs["assigned"]))
        assert assigned.assigned_officer_id == refs["officer_a_id"]
    activated = _post(admin_client, f"/admin/officers/{OFFICER_B}/active", {"active": "active"})
    assert activated.status_code == 302
    with admin_app.app_context():
        stored = db.session.scalar(select(User).where(User.external_id == OFFICER_B))
        assert stored.active is True
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "officer_activated")) is not None
    for external_id in (STUDENT_ID, ADMIN_ID):
        rejected = _post(admin_client, f"/admin/officers/{external_id}/active", {"active": "inactive"})
        assert rejected.status_code == 404
    with admin_app.app_context():
        student = db.session.scalar(select(User).where(User.external_id == STUDENT_ID))
        administrator = db.session.scalar(select(User).where(User.external_id == ADMIN_ID))
        assert student.active is True
        assert administrator.active is True
    listing = admin_client.get("/admin/cases")
    assert INACTIVE_OFFICER.encode() in listing.data
    assert b"(inactive)" in listing.data


def test_case_filters_assignment_and_reassignment(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    new_cases = admin_client.get("/admin/cases?status=New")
    assert refs["unassigned"].encode() in new_cases.data
    assert refs["assigned"].encode() not in new_cases.data
    unassigned = admin_client.get("/admin/cases?assignment=unassigned")
    assert refs["unassigned"].encode() in unassigned.data
    assert refs["waiting"].encode() in unassigned.data
    assert refs["assigned"].encode() not in unassigned.data
    assert DESCRIPTION.encode() not in unassigned.data
    assert admin_client.get("/admin/cases?status=Resolved").status_code == 400
    assert admin_client.get("/admin/cases/1/assignment").status_code == 404
    assigned = _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": ""},
    )
    assert assigned.status_code == 302
    assert _case(admin_app, refs["unassigned"])["officer_id"] == refs["officer_a_id"]
    assert _case(admin_app, refs["unassigned"])["status"] == "New"
    with admin_app.app_context():
        log = db.session.scalar(select(AuditLog).where(AuditLog.details == f"unassigned -> {OFFICER_A}"))
        assert log.action == "case_assigned"
        assert log.record_id == refs["unassigned"]
        assert DESCRIPTION not in log.details
        assert NOTE_BODY not in log.details
    moved = _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_B, "expected_officer_external_id": OFFICER_A},
    )
    assert moved.status_code == 302
    with admin_app.app_context():
        officer_b = db.session.scalar(select(User).where(User.external_id == OFFICER_B))
        officer_b_id = officer_b.id
        log = db.session.scalar(
            select(AuditLog).where(AuditLog.details == f"{OFFICER_A} -> {OFFICER_B}")
        )
        assert log is not None
    assert _case(admin_app, refs["unassigned"])["officer_id"] == officer_b_id
    same = _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_B, "expected_officer_external_id": OFFICER_B},
    )
    assert same.status_code == 400
    assert b"already assigned" in same.data
    assert _case(admin_app, refs["unassigned"])["officer_id"] == officer_b_id
    with admin_app.app_context():
        details = db.session.scalars(select(AuditLog.details).where(AuditLog.action == "case_assigned")).all()
        assert details.count(f"{OFFICER_B} -> {OFFICER_B}") == 0
    stale = _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": ""},
    )
    assert stale.status_code == 400
    assert b"Refresh the page" in stale.data
    assert _case(admin_app, refs["unassigned"])["officer_id"] == officer_b_id


def test_ineligible_assignees_and_digit_reference(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    with admin_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == refs["waiting"]))
        case.reference = "1234567890123456"
        db.session.commit()
        numeric_id = case.id
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    assert admin_client.get(f"/admin/cases/{numeric_id}/assignment").status_code == 404
    page = admin_client.get("/admin/cases/1234567890123456/assignment")
    assert page.status_code == 200
    assert INACTIVE_OFFICER.encode() not in page.data
    assert STUDENT_ID.encode() in page.data
    for external_id in (INACTIVE_OFFICER, STUDENT_ID, ADMIN_ID):
        rejected = _post(
            admin_client,
            "/admin/cases/1234567890123456/assignment",
            {"officer_external_id": external_id, "expected_officer_external_id": ""},
        )
        assert rejected.status_code == 400
        assert _case(admin_app, "1234567890123456")["officer_id"] is None
    missing_csrf = admin_client.post(
        "/admin/cases/1234567890123456/assignment",
        data={"officer_external_id": OFFICER_A, "expected_officer_external_id": ""},
    )
    assert missing_csrf.status_code == 400
    assert _case(admin_app, "1234567890123456")["officer_id"] is None
    assigned = _post(
        admin_client,
        "/admin/cases/1234567890123456/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": ""},
    )
    assert assigned.status_code == 302


def test_assignment_commit_failure_rolls_back(admin_app, admin_client, monkeypatch):
    init_db(admin_app)
    refs = _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    token = _csrf(admin_client, f"/admin/cases/{refs['unassigned']}/assignment")
    before = _case(admin_app, refs["unassigned"])["updated_at"]

    def fail_commit(self):
        raise RuntimeError("database commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = admin_client.post(
        f"/admin/cases/{refs['unassigned']}/assignment",
        data={
            "csrf_token": token,
            "officer_external_id": OFFICER_A,
            "expected_officer_external_id": "",
        },
    )
    monkeypatch.undo()
    assert response.status_code == 400
    assert b"database commit failed" not in response.data
    assert _case(admin_app, refs["unassigned"])["officer_id"] is None
    assert _case(admin_app, refs["unassigned"])["updated_at"] == before
    with admin_app.app_context():
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "case_assigned")) is None


def test_create_admin_cli_is_safe(admin_app, monkeypatch):
    init_db(admin_app)
    passwords = iter((ADMIN_PASSWORD, ADMIN_PASSWORD, "nouppercase1!", "nouppercase1!"))
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(passwords))
    runner = admin_app.test_cli_runner()
    created = runner.invoke(args=["create-admin", "Cli Admin", " CLI.Admin@Uni.ac.uk "])
    assert created.exit_code == 0
    assert ADMIN_PASSWORD not in created.output
    assert "scrypt:" not in created.output
    with admin_app.app_context():
        admin = db.session.scalar(select(User).where(User.email == "cli.admin@uni.ac.uk"))
        assert admin.role == "admin"
        assert admin.active is True
        assert admin.external_id.startswith("A-")
        assert admin.check_password(ADMIN_PASSWORD)
        assert ADMIN_PASSWORD not in admin.password_hash
    duplicate = runner.invoke(args=["create-admin", "Cli Admin", "cli.admin@uni.ac.uk"])
    assert duplicate.exit_code != 0
    assert "already exists" in duplicate.output
    assert ADMIN_PASSWORD not in duplicate.output
    weak = runner.invoke(args=["create-admin", "Weak Admin", "weak-admin@uni.ac.uk"])
    assert weak.exit_code != 0
    assert "nouppercase1!" not in weak.output
    assert "scrypt:" not in weak.output
    with admin_app.app_context():
        assert db.session.scalar(select(User).where(User.email == "weak-admin@uni.ac.uk")) is None
    web = admin_app.test_client()
    assert web.get("/create-admin").status_code == 404
    assert web.post("/create-admin").status_code == 404


def test_audit_viewer_filters_pages_and_hides_ip_addresses(admin_app, admin_client):
    init_db(admin_app)
    _seed(admin_app)
    started = datetime(2024, 2, 1, tzinfo=timezone.utc)
    with admin_app.app_context():
        admin = db.session.scalar(select(User).where(User.external_id == ADMIN_ID))
        for number in range(26):
            db.session.add(
                AuditLog(
                    user_id=admin.id,
                    action="status_updated",
                    record_type="case",
                    record_id=f"{number:016x}",
                    ip_address=IP_ADDRESS,
                    details=f"New -> In Progress {number}",
                    created_at=started + timedelta(minutes=number),
                )
            )
        db.session.commit()
        before = [
            (row.id, row.action, row.details, row.ip_address)
            for row in db.session.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        ]
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    page = admin_client.get("/admin/audit")
    assert page.status_code == 200
    assert IP_ADDRESS.encode() not in page.data
    assert b"System" in page.data
    assert b"Next" in page.data
    filtered = admin_client.get("/admin/audit?action=case_created")
    assert b"Academic" in filtered.data
    assert b"New -> In Progress" not in filtered.data
    assert admin_client.get("/admin/audit?action=not-an-action").status_code == 400
    second = admin_client.get("/admin/audit?page=2")
    assert second.status_code == 200
    assert IP_ADDRESS.encode() not in second.data
    token = _csrf(admin_client, "/admin/audit")
    unchanged = admin_client.post("/admin/audit", data={"csrf_token": token, "action": "case_created"})
    assert unchanged.status_code == 405
    with admin_app.app_context():
        after = [
            (row.id, row.action, row.details, row.ip_address)
            for row in db.session.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        ]
        assert after == before


def test_admin_screens_do_not_disclose_confidential_case_content(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": ""},
    )
    pages = [
        admin_client.get("/dashboard/admin"),
        admin_client.get("/admin/users"),
        admin_client.get("/admin/cases"),
        admin_client.get(f"/admin/cases/{refs['unassigned']}/assignment"),
        admin_client.get("/admin/audit"),
    ]
    secret_values = (
        DESCRIPTION,
        NOTE_BODY,
        MESSAGE_BODY,
        EVIDENCE_NAME,
        HASH_MARKER,
        ADMIN_PASSWORD,
        admin_app.config["TEST_NOTES_KEY"],
        admin_app.config["TEST_MESSAGES_KEY"],
        IP_ADDRESS,
    )
    for page in pages:
        assert page.status_code == 200
        for secret in secret_values:
            assert secret.encode() not in page.data


def _audit_count(app):
    with app.app_context():
        return len(db.session.scalars(select(AuditLog.id)).all())


def test_stale_same_officer_form_asks_for_refresh(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    moved = _post(
        admin_client,
        f"/admin/cases/{refs['assigned']}/assignment",
        {"officer_external_id": OFFICER_B, "expected_officer_external_id": OFFICER_A},
    )
    assert moved.status_code == 302
    before = _case(admin_app, refs["assigned"])
    audits = _audit_count(admin_app)
    stale = _post(
        admin_client,
        f"/admin/cases/{refs['assigned']}/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": OFFICER_A},
    )
    assert stale.status_code == 400
    assert b"already assigned" not in stale.data
    assert b"Refresh the page" in stale.data
    assert DESCRIPTION.encode() not in stale.data
    after = _case(admin_app, refs["assigned"])
    assert after["officer_id"] == before["officer_id"]
    assert after["updated_at"] == before["updated_at"]
    assert after["status"] == before["status"]
    assert _audit_count(admin_app) == audits


def test_same_officer_noop_preserves_timestamp_and_audit(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    assigned = _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": ""},
    )
    assert assigned.status_code == 302
    before = _case(admin_app, refs["unassigned"])
    audits = _audit_count(admin_app)
    same = _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": OFFICER_A},
    )
    assert same.status_code == 400
    assert b"already assigned" in same.data
    after = _case(admin_app, refs["unassigned"])
    assert after["officer_id"] == before["officer_id"]
    assert after["updated_at"] == before["updated_at"]
    assert after["status"] == "New"
    assert _audit_count(admin_app) == audits


def test_assignment_rejects_officer_who_became_inactive(admin_app, admin_client, monkeypatch):
    from sqlalchemy.sql.dml import Update

    init_db(admin_app)
    refs = _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    token = _csrf(admin_client, f"/admin/cases/{refs['unassigned']}/assignment")
    before = _case(admin_app, refs["unassigned"])
    audits = _audit_count(admin_app)
    original = Session.execute
    state = {"deactivate": True}

    def execute(self, statement, *args, **kwargs):
        if state["deactivate"] and isinstance(statement, Update):
            state["deactivate"] = False
            officer = self.get(User, refs["officer_a_id"])
            officer.active = False
            self.flush()
        return original(self, statement, *args, **kwargs)

    monkeypatch.setattr(Session, "execute", execute)
    response = admin_client.post(
        f"/admin/cases/{refs['unassigned']}/assignment",
        data={
            "csrf_token": token,
            "officer_external_id": OFFICER_A,
            "expected_officer_external_id": "",
        },
    )
    monkeypatch.undo()
    assert response.status_code == 400
    assert b"The assignment could not be completed" in response.data
    assert b"database" not in response.data.lower()
    assert DESCRIPTION.encode() not in response.data
    after = _case(admin_app, refs["unassigned"])
    assert after["officer_id"] is None
    assert after["updated_at"] == before["updated_at"]
    assert after["status"] == "New"
    assert _audit_count(admin_app) == audits
    with admin_app.app_context():
        officer = db.session.get(User, refs["officer_a_id"])
        assert officer.active is True


def test_officer_status_post_without_csrf_does_not_change_account(admin_app, admin_client):
    init_db(admin_app)
    _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    response = admin_client.post(
        f"/admin/officers/{OFFICER_B}/active",
        data={"active": "inactive"},
    )
    assert response.status_code == 400
    with admin_app.app_context():
        officer = db.session.scalar(select(User).where(User.external_id == OFFICER_B))
        assert officer.active is True
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "officer_deactivated")) is None


def test_officer_creation_commit_failure_rolls_back(admin_app, admin_client, monkeypatch):
    init_db(admin_app)
    _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    token = _csrf(admin_client, "/admin/users")
    audits = _audit_count(admin_app)

    def fail_commit(self):
        raise RuntimeError("database commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = admin_client.post(
        "/admin/officers",
        data={
            "csrf_token": token,
            "name": "Rollback Officer",
            "email": "rollback-officer@uni.ac.uk",
            "password": OFFICER_PASSWORD,
            "confirm_password": OFFICER_PASSWORD,
        },
    )
    monkeypatch.undo()
    assert response.status_code == 400
    assert b"could not be created" in response.data
    assert b"database commit failed" not in response.data
    assert OFFICER_PASSWORD.encode() not in response.data
    with admin_app.app_context():
        created = db.session.scalar(select(User).where(User.email == "rollback-officer@uni.ac.uk"))
        assert created is None
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "officer_created")) is None
    assert _audit_count(admin_app) == audits


def test_officer_status_commit_failure_rolls_back(admin_app, admin_client, monkeypatch):
    init_db(admin_app)
    _seed(admin_app)
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    token = _csrf(admin_client, "/admin/users")
    audits = _audit_count(admin_app)

    def fail_commit(self):
        raise RuntimeError("database commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = admin_client.post(
        f"/admin/officers/{OFFICER_B}/active",
        data={"csrf_token": token, "active": "inactive"},
    )
    monkeypatch.undo()
    assert response.status_code == 302
    page = admin_client.get("/admin/users")
    assert b"could not be updated" in page.data
    assert b"database commit failed" not in page.data
    with admin_app.app_context():
        officer = db.session.scalar(select(User).where(User.external_id == OFFICER_B))
        assert officer.active is True
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "officer_deactivated")) is None
    assert _audit_count(admin_app) == audits


def test_successful_assignment_updates_timestamp(admin_app, admin_client):
    init_db(admin_app)
    refs = _seed(admin_app)
    with admin_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == refs["unassigned"]))
        case.updated_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
        db.session.commit()
    before = _case(admin_app, refs["unassigned"])["updated_at"]
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)
    assigned = _post(
        admin_client,
        f"/admin/cases/{refs['unassigned']}/assignment",
        {"officer_external_id": OFFICER_A, "expected_officer_external_id": ""},
    )
    assert assigned.status_code == 302
    after = _case(admin_app, refs["unassigned"])
    assert after["officer_id"] == refs["officer_a_id"]
    assert after["updated_at"] != before
    assert after["status"] == "New"


def test_unique_email_constraint_rejects_second_officer(admin_app, admin_client, monkeypatch):
    from app.forms import OfficerCreateForm

    init_db(admin_app)
    _seed(admin_app)
    with admin_app.app_context():
        committed = _user(
            "O-" + "f" * 16,
            "racer@uni.ac.uk",
            "officer",
            "Committed Officer",
            password=OFFICER_PASSWORD,
        )
        db.session.add(committed)
        db.session.commit()
    _login(admin_client, "admin@uni.ac.uk", ADMIN_PASSWORD)

    def skip_duplicate_check(self, field):
        return None

    monkeypatch.setattr(OfficerCreateForm, "validate_email", skip_duplicate_check)
    response = _post(
        admin_client,
        "/admin/officers",
        {
            "name": "Losing Officer",
            "email": "racer@uni.ac.uk",
            "password": OFFICER_PASSWORD,
            "confirm_password": OFFICER_PASSWORD,
        },
    )
    assert response.status_code == 400
    assert b"already exists" in response.data
    assert b"UNIQUE constraint" not in response.data
    assert b"sqlite" not in response.data.lower()
    assert OFFICER_PASSWORD.encode() not in response.data
    with admin_app.app_context():
        matches = db.session.scalars(select(User).where(User.email == "racer@uni.ac.uk")).all()
        assert len(matches) == 1
        assert matches[0].name == "Committed Officer"
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "officer_created")) is None
