import re
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import create_app, init_db
from app.crypto import decrypt_note, encrypt_note
from app.extensions import db
from app.message_crypto import decrypt_message, encrypt_message
from app.models import AuditLog, Case, Evidence, Message, Note, User

VALID_PASSWORD = "Student-pass-1!"
OFFICER_PASSWORD = "Officer-pass-1!"
DESCRIPTION = "I need help arranging support for my coursework."
NOTE_TEXT = "Private staff observation about this student."
PDF = b"%PDF-1.4\n%UNIQUEBODYMARKER\n"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_UPLOADS = PROJECT_ROOT / "uploads"
CLOSED_MESSAGE = "This request is closed, so a message cannot be sent."
UNASSIGNED_MESSAGE = (
    "A support officer has not been assigned yet, so a message cannot be sent."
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
def message_app(tmp_path):
    before_uploads = _project_upload_snapshot()
    upload_dir = tmp_path / "uploads"
    notes_key = Fernet.generate_key().decode()
    messages_key = Fernet.generate_key().decode()
    assert notes_key != messages_key
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + (tmp_path / "messages.db").as_posix(),
            "UPLOAD_FOLDER": str(upload_dir),
            "NOTES_FERNET_KEY": notes_key,
            "MESSAGES_FERNET_KEY": messages_key,
        }
    )
    resolved = Path(application.config["UPLOAD_FOLDER"]).resolve()
    assert resolved == upload_dir.resolve()
    assert PROJECT_ROOT.resolve() not in resolved.parents
    yield application
    assert _project_upload_snapshot() == before_uploads


@pytest.fixture
def message_client(message_app):
    return message_app.test_client()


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
        token_path = path.removesuffix("/messages").removesuffix("/status").removesuffix("/notes")
    payload = dict(data)
    payload["csrf_token"] = _csrf(client, token_path)
    return client.post(path, data=payload)


def _login(client, email, password=VALID_PASSWORD):
    response = _post(client, "/login", {"email": email, "password": password})
    assert response.status_code == 302
    return response


def _user(external_id, email, role, name, active=True):
    user = User(
        external_id=external_id,
        name=name,
        email=email,
        course="Computing",
        role=role,
        active=active,
    )
    user.set_password(OFFICER_PASSWORD if role == "officer" else VALID_PASSWORD)
    return user


def _seed(app, status="New", assigned=True):
    with app.app_context():
        student = _user("STU-1", "ada@uni.ac.uk", "student", "Ada Lovelace")
        other_student = _user("STU-2", "ben@uni.ac.uk", "student", "Ben Stone")
        officer = _user("OFF-1", "officer@uni.ac.uk", "officer", "Owen Officer")
        other_officer = _user("OFF-2", "other-officer@uni.ac.uk", "officer", "Other Officer")
        admin = _user("ADM-1", "admin@uni.ac.uk", "admin", "Admin User")
        db.session.add_all([student, other_student, officer, other_officer, admin])
        db.session.flush()
        case = Case(
            student_id=student.id,
            category="Academic",
            description=DESCRIPTION,
            status=status,
            assigned_officer_id=officer.id if assigned else None,
        )
        foreign = Case(
            student_id=other_student.id,
            category="Wellbeing",
            description="Ben's private request.",
            status="New",
            assigned_officer_id=other_officer.id,
        )
        db.session.add_all([case, foreign])
        db.session.commit()
        return {
            "reference": case.reference,
            "case_id": case.id,
            "student_id": student.id,
            "officer_id": officer.id,
            "foreign": foreign.reference,
        }


def _rows(app):
    with app.app_context():
        stored = db.session.scalars(select(Message).order_by(Message.id)).all()
        return [
            {
                "id": item.id,
                "case_id": item.case_id,
                "sender_id": item.sender_id,
                "body": item.body,
                "created_at": item.created_at,
            }
            for item in stored
        ]


def _case_row(app, reference):
    with app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == reference))
        return {
            "status": case.status,
            "officer_id": case.assigned_officer_id,
            "updated_at": case.updated_at,
            "description": case.description,
        }


def _send(client, path, body, **extra):
    return _post(client, path, {"body": body, **extra})


def test_student_and_officer_exchange_messages(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    past = datetime(2020, 1, 1, tzinfo=timezone.utc)
    with message_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == refs["reference"]))
        case.updated_at = past
        db.session.commit()
    _login(message_client, "ada@uni.ac.uk")
    student_text = "Thank you"
    sent = _send(message_client, f"/cases/{refs['reference']}/messages", student_text)
    assert sent.status_code == 302
    assert sent.headers["Location"].endswith(f"/cases/{refs['reference']}#messages")
    student_page = message_client.get(f"/cases/{refs['reference']}")
    assert student_page.status_code == 200
    assert b"Ada Lovelace" in student_page.data
    assert b"Student" in student_page.data
    assert student_text.encode() in student_page.data
    stored = _rows(message_app)
    assert len(stored) == 1
    assert stored[0]["sender_id"] == refs["student_id"]
    assert stored[0]["case_id"] == refs["case_id"]
    assert student_text not in stored[0]["body"]
    assert stored[0]["body"].startswith("gAAAA")
    with message_app.app_context():
        assert decrypt_message(stored[0]["body"]) == student_text
        log = db.session.scalar(select(AuditLog).where(AuditLog.action == "message_created"))
        assert log.record_type == "message"
        assert log.record_id == str(stored[0]["id"])
        assert log.details == ""
        assert student_text not in log.details
        assert stored[0]["body"] not in log.details
    assert _case_row(message_app, refs["reference"])["status"] == "New"
    assert _case_row(message_app, refs["reference"])["updated_at"] != past
    assert b"gAAAA" not in student_page.data

    officer = message_app.test_client()
    _login(officer, "officer@uni.ac.uk", OFFICER_PASSWORD)
    officer_page = officer.get(f"/officer/cases/{refs['reference']}")
    assert student_text.encode() in officer_page.data
    reply = "Please send the form\nby Friday."
    replied = _send(officer, f"/officer/cases/{refs['reference']}/messages", reply)
    assert replied.status_code == 302
    assert replied.headers["Location"].endswith(f"/officer/cases/{refs['reference']}#messages")
    student_again = message_client.get(f"/cases/{refs['reference']}")
    assert b"Owen Officer" in student_again.data
    assert b"Support officer" in student_again.data
    assert b"Please send the form\nby Friday." in student_again.data
    assert b"Internal notes" not in student_again.data
    assert _case_row(message_app, refs["reference"])["status"] == "New"
    assert len(_rows(message_app)) == 2


def test_forged_sender_fields_are_ignored(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    _login(message_client, "ada@uni.ac.uk")
    response = _send(
        message_client,
        f"/cases/{refs['reference']}/messages",
        "Thank you",
        sender_id="999",
        case_id="999",
        recipient_id="5",
        assigned_officer_id="8",
        status="Closed",
        created_at="1999-01-01T00:00:00",
    )
    assert response.status_code == 302
    stored = _rows(message_app)
    assert stored[0]["sender_id"] == refs["student_id"]
    assert stored[0]["case_id"] == refs["case_id"]
    assert stored[0]["created_at"].year == 2026
    case = _case_row(message_app, refs["reference"])
    assert case["status"] == "New"
    assert case["officer_id"] == refs["officer_id"]
    page = message_client.get(f"/cases/{refs['reference']}")
    assert b"1999-01-01" not in page.data


def test_messages_are_ordered_by_time_then_id(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    early = datetime(2024, 1, 1, tzinfo=timezone.utc)
    tie = datetime(2024, 3, 1, tzinfo=timezone.utc)
    late = datetime(2024, 6, 1, tzinfo=timezone.utc)
    with message_app.app_context():
        db.session.add_all(
            [
                Message(
                    case_id=refs["case_id"],
                    sender_id=refs["student_id"],
                    body=encrypt_message("late-text"),
                    created_at=late,
                ),
                Message(
                    case_id=refs["case_id"],
                    sender_id=refs["officer_id"],
                    body=encrypt_message("early-text"),
                    created_at=early,
                ),
                Message(
                    case_id=refs["case_id"],
                    sender_id=refs["student_id"],
                    body=encrypt_message("tie-a"),
                    created_at=tie,
                ),
                Message(
                    case_id=refs["case_id"],
                    sender_id=refs["officer_id"],
                    body=encrypt_message("tie-b"),
                    created_at=tie,
                ),
            ]
        )
        db.session.commit()
    _login(message_client, "ada@uni.ac.uk")
    page = message_client.get(f"/cases/{refs['reference']}").get_data(as_text=True)
    positions = [page.index(text) for text in ("early-text", "tie-a", "tie-b", "late-text")]
    assert positions == sorted(positions)


@pytest.mark.parametrize("body", ["", "   ", " \n\t "])
def test_empty_messages_are_rejected(message_app, message_client, body):
    init_db(message_app)
    refs = _seed(message_app)
    before = _case_row(message_app, refs["reference"])["updated_at"]
    _login(message_client, "ada@uni.ac.uk")
    response = _send(message_client, f"/cases/{refs['reference']}/messages", body)
    assert response.status_code == 400
    assert b"Enter a message." in response.data
    assert _rows(message_app) == []
    assert _case_row(message_app, refs["reference"])["updated_at"] == before


def test_length_limits(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    _login(message_client, "ada@uni.ac.uk")
    accepted = _send(message_client, f"/cases/{refs['reference']}/messages", "n" * 4000)
    assert accepted.status_code == 302
    too_long = _send(message_client, f"/cases/{refs['reference']}/messages", "n" * 4001)
    assert too_long.status_code == 400
    assert b"4000" in too_long.data
    stored = _rows(message_app)
    assert len(stored) == 1
    with message_app.app_context():
        assert decrypt_message(stored[0]["body"]) == "n" * 4000


def test_missing_csrf_saves_nothing(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    before = _case_row(message_app, refs["reference"])["updated_at"]
    _login(message_client, "ada@uni.ac.uk")
    response = message_client.post(
        f"/cases/{refs['reference']}/messages",
        data={"body": "Thank you"},
    )
    assert response.status_code == 400
    assert _rows(message_app) == []
    assert _case_row(message_app, refs["reference"])["updated_at"] == before


def test_anonymous_messaging_redirects_to_login(message_client):
    assert "/login" in message_client.get("/cases/abcdefabcdefabcd").headers["Location"]
    assert "/login" in message_client.get("/officer/cases/abcdefabcdefabcd").headers["Location"]
    token = _csrf(message_client, "/login")
    student_post = message_client.post(
        "/cases/abcdefabcdefabcd/messages",
        data={"csrf_token": token, "body": "Hello"},
    )
    officer_post = message_client.post(
        "/officer/cases/abcdefabcdefabcd/messages",
        data={"csrf_token": token, "body": "Hello"},
    )
    assert student_post.status_code == officer_post.status_code == 302
    assert "/login" in student_post.headers["Location"]
    assert "/login" in officer_post.headers["Location"]


def test_other_student_and_unassigned_officer_cannot_use_the_thread(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    _login(message_client, "ada@uni.ac.uk")
    _send(message_client, f"/cases/{refs['reference']}/messages", "Private reply")
    outsider = message_app.test_client()
    _login(outsider, "ben@uni.ac.uk")
    viewed = outsider.get(f"/cases/{refs['reference']}")
    posted = _post(
        outsider,
        f"/cases/{refs['reference']}/messages",
        {"body": "I should not send this"},
        token_path="/dashboard/student",
    )
    assert viewed.status_code == posted.status_code == 404
    assert b"Page not available" in viewed.data
    assert b"Page not available" in posted.data
    assert b"Private reply" not in viewed.data
    assert b"Private reply" not in posted.data
    assert len(_rows(message_app)) == 1

    stranger = message_app.test_client()
    _login(stranger, "other-officer@uni.ac.uk", OFFICER_PASSWORD)
    hidden = stranger.get(f"/officer/cases/{refs['reference']}")
    denied = _post(
        stranger,
        f"/officer/cases/{refs['reference']}/messages",
        {"body": "Wrong officer"},
        token_path="/dashboard/officer",
    )
    student_on_officer_route = _post(
        outsider,
        f"/officer/cases/{refs['reference']}/messages",
        {"body": "Student on officer route"},
        token_path="/dashboard/student",
    )
    officer_on_student_route = _post(
        stranger,
        f"/cases/{refs['reference']}/messages",
        {"body": "Officer on student route"},
        token_path="/dashboard/officer",
    )
    assert student_on_officer_route.status_code == officer_on_student_route.status_code == 403
    assert hidden.status_code == denied.status_code == 404
    assert b"Private reply" not in hidden.data
    assert len(_rows(message_app)) == 1

    with message_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == refs["reference"]))
        case.assigned_officer_id = None
        db.session.commit()
    unassigned = message_app.test_client()
    _login(unassigned, "officer@uni.ac.uk", OFFICER_PASSWORD)
    missed = unassigned.get(f"/officer/cases/{refs['reference']}")
    blocked = _post(
        unassigned,
        f"/officer/cases/{refs['reference']}/messages",
        {"body": "Still mine"},
        token_path="/dashboard/officer",
    )
    assert missed.status_code == blocked.status_code == 404
    assert len(_rows(message_app)) == 1


def test_administrator_receives_403(message_app):
    init_db(message_app)
    refs = _seed(message_app)
    admin = message_app.test_client()
    _login(admin, "admin@uni.ac.uk")
    token = _csrf(admin, "/dashboard/admin")
    responses = [
        admin.get(f"/cases/{refs['reference']}"),
        admin.post(
            f"/cases/{refs['reference']}/messages",
            data={"csrf_token": token, "body": "Admin note"},
        ),
        admin.get(f"/officer/cases/{refs['reference']}"),
        admin.post(
            f"/officer/cases/{refs['reference']}/messages",
            data={"csrf_token": token, "body": "Admin note"},
        ),
    ]
    assert [item.status_code for item in responses] == [403, 403, 403, 403]
    assert _rows(message_app) == []


def test_closed_cases_reject_messages_until_reopened(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app, status="Closed")
    before = _case_row(message_app, refs["reference"])["updated_at"]
    _login(message_client, "ada@uni.ac.uk")
    student_page = message_client.get(f"/cases/{refs['reference']}")
    student_post = _send(message_client, f"/cases/{refs['reference']}/messages", "Please reopen")
    assert CLOSED_MESSAGE.encode() in student_page.data
    assert b"Send message" not in student_page.data
    assert student_post.status_code == 400
    assert CLOSED_MESSAGE.encode() in student_post.data
    officer = message_app.test_client()
    _login(officer, "officer@uni.ac.uk", OFFICER_PASSWORD)
    officer_page = officer.get(f"/officer/cases/{refs['reference']}")
    officer_post = _send(officer, f"/officer/cases/{refs['reference']}/messages", "Still closed")
    assert CLOSED_MESSAGE.encode() in officer_page.data
    assert officer_post.status_code == 400
    assert _rows(message_app) == []
    assert _case_row(message_app, refs["reference"])["updated_at"] == before
    reopened = _post(
        officer,
        f"/officer/cases/{refs['reference']}/status",
        {"status": "In Progress"},
    )
    assert reopened.status_code == 302
    assert _case_row(message_app, refs["reference"])["status"] == "In Progress"
    sent = _send(message_client, f"/cases/{refs['reference']}/messages", "Thank you")
    assert sent.status_code == 302
    assert _case_row(message_app, refs["reference"])["status"] == "In Progress"
    assert len(_rows(message_app)) == 1


def test_unassigned_case_rejects_a_student_message(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app, assigned=False)
    before = _case_row(message_app, refs["reference"])["updated_at"]
    _login(message_client, "ada@uni.ac.uk")
    page = message_client.get(f"/cases/{refs['reference']}")
    response = _send(message_client, f"/cases/{refs['reference']}/messages", "Is anyone there?")
    assert UNASSIGNED_MESSAGE.encode() in page.data
    assert b"Send message" not in page.data
    assert response.status_code == 400
    assert UNASSIGNED_MESSAGE.encode() in response.data
    assert DESCRIPTION.encode() in page.data
    assert _rows(message_app) == []
    assert _case_row(message_app, refs["reference"])["updated_at"] == before
    with message_app.app_context():
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "message_created")) is None


def test_numeric_case_id_is_rejected_and_digit_reference_works(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    with message_app.app_context():
        case = db.session.get(Case, refs["case_id"])
        case.reference = "1234567890123456"
        db.session.commit()
        numeric_id = case.id
    assert str(numeric_id) != "1234567890123456"
    _login(message_client, "ada@uni.ac.uk")
    by_number = _send(message_client, f"/cases/{numeric_id}/messages", "Thank you")
    assert by_number.status_code == 404
    assert b"Page not available" in by_number.data
    assert _rows(message_app) == []
    by_reference = _send(message_client, "/cases/1234567890123456/messages", "Thank you")
    assert by_reference.status_code == 302
    stored = _rows(message_app)
    assert len(stored) == 1
    with message_app.app_context():
        assert decrypt_message(stored[0]["body"]) == "Thank you"
    officer = message_app.test_client()
    _login(officer, "officer@uni.ac.uk", OFFICER_PASSWORD)
    officer_number = _post(
        officer,
        f"/officer/cases/{numeric_id}/messages",
        {"body": "Reply"},
        token_path="/officer/cases/1234567890123456",
    )
    assert officer_number.status_code == 404
    officer_reference = _send(officer, "/officer/cases/1234567890123456/messages", "Reply")
    assert officer_reference.status_code == 302
    assert len(_rows(message_app)) == 2


def test_message_html_is_escaped_and_newlines_are_preserved(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    _login(message_client, "ada@uni.ac.uk")
    body = "Hello\n<script>alert(1)</script>"
    assert _send(message_client, f"/cases/{refs['reference']}/messages", body).status_code == 302
    page = message_client.get(f"/cases/{refs['reference']}")
    assert b"Hello\n&lt;script&gt;alert(1)&lt;/script&gt;" in page.data
    assert b"<script>alert(1)</script>" not in page.data
    officer = message_app.test_client()
    _login(officer, "officer@uni.ac.uk", OFFICER_PASSWORD)
    officer_page = officer.get(f"/officer/cases/{refs['reference']}")
    assert b"<script>alert(1)</script>" not in officer_page.data
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in officer_page.data
    for template in ("cases/detail.html", "officer/detail.html"):
        source = (PROJECT_ROOT / "app" / "templates" / template).read_text(encoding="utf-8")
        assert "|safe" not in source


def test_message_key_is_separate_and_fail_closed(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    with message_app.app_context():
        message_token = encrypt_message("Student reply")
        note_token = encrypt_note(NOTE_TEXT)
        with pytest.raises(RuntimeError):
            decrypt_note(message_token)
        with pytest.raises(RuntimeError):
            decrypt_message(note_token)
    _login(message_client, "ada@uni.ac.uk")
    assert _send(message_client, f"/cases/{refs['reference']}/messages", "First").status_code == 302
    old_body = _rows(message_app)[0]["body"]
    message_app.config["MESSAGES_FERNET_KEY"] = Fernet.generate_key().decode()
    assert _send(message_client, f"/cases/{refs['reference']}/messages", "Second").status_code == 302
    page = message_client.get(f"/cases/{refs['reference']}")
    assert b"This message could not be read." in page.data
    assert b"Second" in page.data
    assert old_body.encode() not in page.data
    assert b"gAAAA" not in page.data
    assert DESCRIPTION.encode() in page.data

    message_app.config["MESSAGES_FERNET_KEY"] = "not-a-valid-fernet-key"
    invalid = _send(message_client, f"/cases/{refs['reference']}/messages", "Third")
    assert invalid.status_code == 400
    assert b"valid encryption key" in invalid.data
    assert b"not-a-valid-fernet-key" not in invalid.data
    assert b"Third" not in b" ".join(item["body"].encode() for item in _rows(message_app))
    assert len(_rows(message_app)) == 2


def test_missing_message_key_blocks_sending_without_plaintext_storage(tmp_path):
    before_uploads = _project_upload_snapshot()
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + (tmp_path / "no-message-key.db").as_posix(),
            "UPLOAD_FOLDER": str(tmp_path / "no-key-uploads"),
            "NOTES_FERNET_KEY": Fernet.generate_key().decode(),
            "MESSAGES_FERNET_KEY": None,
        }
    )
    init_db(application)
    refs = _seed(application)
    client = application.test_client()
    _login(client, "ada@uni.ac.uk")
    blocked = _send(client, f"/cases/{refs['reference']}/messages", "Plaintext fallback")
    assert blocked.status_code == 400
    assert b"valid encryption key" in blocked.data
    assert b"MESSAGES_FERNET_KEY is not set" not in blocked.data
    assert DESCRIPTION.encode() in blocked.data
    with application.app_context():
        assert db.session.scalars(select(Message)).all() == []
    officer = application.test_client()
    _login(officer, "officer@uni.ac.uk", OFFICER_PASSWORD)
    noted = _post(
        officer,
        f"/officer/cases/{refs['reference']}/notes",
        {"body": NOTE_TEXT},
    )
    assert noted.status_code == 302
    student_page = client.get(f"/cases/{refs['reference']}")
    assert DESCRIPTION.encode() in student_page.data
    assert NOTE_TEXT.encode() not in student_page.data
    assert b"Internal notes" not in student_page.data
    assert _project_upload_snapshot() == before_uploads


def test_malformed_token_does_not_hide_a_valid_message(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    with message_app.app_context():
        db.session.add_all(
            [
                Message(
                    case_id=refs["case_id"],
                    sender_id=refs["student_id"],
                    body="not-a-fernet-token",
                ),
                Message(
                    case_id=refs["case_id"],
                    sender_id=refs["officer_id"],
                    body=encrypt_message("Readable reply"),
                ),
            ]
        )
        db.session.commit()
    _login(message_client, "ada@uni.ac.uk")
    page = message_client.get(f"/cases/{refs['reference']}")
    assert b"This message could not be read." in page.data
    assert b"Readable reply" in page.data
    assert b"not-a-fernet-token" not in page.data


def test_staff_notes_stay_off_the_student_page(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    officer = message_app.test_client()
    _login(officer, "officer@uni.ac.uk", OFFICER_PASSWORD)
    assert _post(
        officer,
        f"/officer/cases/{refs['reference']}/notes",
        {"body": NOTE_TEXT},
    ).status_code == 302
    assert _send(officer, f"/officer/cases/{refs['reference']}/messages", "Hello Ada").status_code == 302
    officer_page = officer.get(f"/officer/cases/{refs['reference']}")
    assert NOTE_TEXT.encode() in officer_page.data
    assert b"Internal notes" in officer_page.data
    assert b"Hello Ada" in officer_page.data
    _login(message_client, "ada@uni.ac.uk")
    student_page = message_client.get(f"/cases/{refs['reference']}")
    assert b"Hello Ada" in student_page.data
    assert NOTE_TEXT.encode() not in student_page.data
    assert b"Internal notes" not in student_page.data
    with message_app.app_context():
        note = db.session.scalar(select(Note))
        assert note.body.encode() not in student_page.data
        assert NOTE_TEXT not in note.body


def test_commit_failure_rolls_back_message_audit_and_timestamp(
    message_app, message_client, monkeypatch
):
    init_db(message_app)
    refs = _seed(message_app)
    with message_app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == refs["reference"]))
        case.updated_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
        db.session.commit()
    before = _case_row(message_app, refs["reference"])["updated_at"]
    _login(message_client, "ada@uni.ac.uk")
    token = _csrf(message_client, f"/cases/{refs['reference']}")

    def fail_commit(self):
        raise RuntimeError("database commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = message_client.post(
        f"/cases/{refs['reference']}/messages",
        data={"csrf_token": token, "body": "Thank you"},
    )
    monkeypatch.undo()
    assert response.status_code == 400
    assert b"database commit failed" not in response.data
    assert b"The message could not be sent." in response.data
    assert _rows(message_app) == []
    assert _case_row(message_app, refs["reference"])["updated_at"] == before
    with message_app.app_context():
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "message_created")) is None


def test_message_evidence_status_and_note_forms_coexist(message_app, message_client):
    init_db(message_app)
    refs = _seed(message_app)
    _login(message_client, "ada@uni.ac.uk")
    evidence = _post(
        message_client,
        f"/cases/{refs['reference']}/evidence",
        {"evidence": (BytesIO(PDF), "letter.pdf")},
        token_path=f"/cases/{refs['reference']}",
    )
    assert evidence.status_code == 302
    assert _send(message_client, f"/cases/{refs['reference']}/messages", "File uploaded").status_code == 302
    officer = message_app.test_client()
    _login(officer, "officer@uni.ac.uk", OFFICER_PASSWORD)
    assert _post(
        officer,
        f"/officer/cases/{refs['reference']}/status",
        {"status": "Awaiting Student"},
    ).status_code == 302
    assert _post(
        officer,
        f"/officer/cases/{refs['reference']}/notes",
        {"body": NOTE_TEXT},
    ).status_code == 302
    assert _send(
        officer,
        f"/officer/cases/{refs['reference']}/messages",
        "I have the file",
    ).status_code == 302
    case = _case_row(message_app, refs["reference"])
    assert case["status"] == "Awaiting Student"
    assert case["officer_id"] == refs["officer_id"]
    student_page = message_client.get(f"/cases/{refs['reference']}")
    assert b"letter.pdf" in student_page.data
    assert b"multipart/form-data" in student_page.data
    assert b"File uploaded" in student_page.data
    assert b"I have the file" in student_page.data
    assert NOTE_TEXT.encode() not in student_page.data
    officer_page = officer.get(f"/officer/cases/{refs['reference']}")
    assert b"File uploaded" in officer_page.data
    assert NOTE_TEXT.encode() in officer_page.data
    assert b"Awaiting Student" in officer_page.data
    assert b"multipart/form-data" not in officer_page.data
    with message_app.app_context():
        assert db.session.scalar(select(Evidence).where(Evidence.case_id == refs["case_id"])) is not None
        assert db.session.scalar(select(Note).where(Note.case_id == refs["case_id"])) is not None
        assert len(db.session.scalars(select(Message)).all()) == 2
