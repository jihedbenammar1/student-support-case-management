import re
from urllib.parse import urlparse

from sqlalchemy import select

from app import init_db
from app.extensions import db
from app.models import CATEGORIES, AuditLog, Case, Note, User

VALID_PASSWORD = "Student-pass-1!"
DESCRIPTION = "I need help arranging support for my coursework."
SECRET_NOTE = "Staff only: private medical note"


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


def _login(client, email="ada@uni.ac.uk", password=VALID_PASSWORD):
    return _post(client, "/login", {"email": email, "password": password})


def _student(client, email, name):
    _register(client, email=email, name=name)
    assert _login(client, email=email).status_code == 302


def _submit(client, category="Academic", description=DESCRIPTION, **extra):
    return _post(
        client,
        "/cases/new",
        {"category": category, "description": description, **extra},
    )


def _path(response):
    location = response.headers["Location"]
    if location.startswith("http"):
        return urlparse(location).path
    return location


def _stored_cases(app):
    with app.app_context():
        rows = db.session.scalars(select(Case).order_by(Case.id)).all()
        return [
            {
                "id": case.id,
                "reference": case.reference,
                "student_id": case.student_id,
                "category": case.category,
                "description": case.description,
                "status": case.status,
                "officer_id": case.assigned_officer_id,
                "created_at": case.created_at,
                "updated_at": case.updated_at,
            }
            for case in rows
        ]


def test_anonymous_users_cannot_submit_or_view_cases(client):
    for path in ("/cases/new", "/cases", "/cases/1", "/cases/abcdefabcdefabcd"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]
    posted = _post(
        client,
        "/cases/new",
        {"category": "Academic", "description": DESCRIPTION},
        token_path="/login",
    )
    assert posted.status_code == 302
    assert "/login" in posted.headers["Location"]


def test_student_submits_a_new_case_for_the_signed_in_account(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    form = client.get("/cases/new")
    assert b'name="status"' not in form.data
    assert b'name="student_id"' not in form.data
    assert b'name="assigned_officer_id"' not in form.data

    response = _submit(client, description="I need help with O'Brien's timetable.")
    assert response.status_code == 302
    page = client.get(_path(response))
    assert page.status_code == 200
    assert b"Support request submitted." in page.data
    assert b"New" in page.data
    assert b"O&#39;Brien&#39;s timetable." in page.data or b"O'Brien's timetable." in page.data

    stored = _stored_cases(app)
    assert len(stored) == 1
    case = stored[0]
    assert case["status"] == "New"
    assert case["category"] == "Academic"
    assert case["officer_id"] is None
    assert case["created_at"] is not None
    assert case["updated_at"] is not None
    assert re.fullmatch(r"[0-9a-f]{16}", case["reference"])
    with app.app_context():
        student = db.session.scalar(select(User).where(User.email == "ada@uni.ac.uk"))
        assert case["student_id"] == student.id
        log = db.session.scalar(select(AuditLog))
        assert log.action == "case_created"
        assert log.record_type == "case"
        assert log.record_id == case["reference"]
        assert log.user_id == student.id
        assert "timetable" not in log.details


def test_every_supported_category_is_accepted(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    for category in CATEGORIES:
        response = _submit(client, category=category, description=f"Support needed for {category} matters.")
        assert response.status_code == 302
    stored = _stored_cases(app)
    assert [case["category"] for case in stored] == list(CATEGORIES)
    assert {case["status"] for case in stored} == {"New"}


def test_invalid_category_is_rejected(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    response = _submit(client, category="Secret")
    assert response.status_code == 400
    assert b"supported category" in response.data.lower()
    assert _stored_cases(app) == []


def test_empty_and_overlong_descriptions_are_rejected(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    empty = _submit(client, description="   ")
    short = _submit(client, description="Too short")
    huge = _submit(client, description="x" * 4001)
    assert empty.status_code == short.status_code == huge.status_code == 400
    assert b"at least 10 characters" in empty.data
    assert b"at least 10 characters" in short.data
    assert b"at most 4000 characters" in huge.data
    assert _stored_cases(app) == []


def test_request_ids_are_unique_and_ignore_posted_values(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    first = _submit(client, reference="ffffffffffffffff")
    second = _submit(client, category="Financial", description="I need advice about my tuition payment.")
    assert first.status_code == second.status_code == 302
    stored = _stored_cases(app)
    references = [case["reference"] for case in stored]
    assert len(set(references)) == 2
    assert "ffffffffffffffff" not in references
    assert _path(first).endswith(references[0])
    assert _path(second).endswith(references[1])


def test_student_identity_is_taken_from_the_account(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    with app.app_context():
        other = User(
            external_id="OTHER-1",
            name="Other Student",
            email="other@uni.ac.uk",
            course="History",
            role="student",
        )
        other.set_password(VALID_PASSWORD)
        db.session.add(other)
        db.session.commit()
        other_id = other.id
    response = _submit(
        client,
        student_id=other_id,
        name="Hacker",
        course="Hacking",
        status="Closed",
        assigned_officer_id=other_id,
    )
    assert response.status_code == 302
    stored = _stored_cases(app)
    assert len(stored) == 1
    with app.app_context():
        ada = db.session.scalar(select(User).where(User.email == "ada@uni.ac.uk"))
        assert stored[0]["student_id"] == ada.id
        assert ada.name == "Ada Student"
        assert ada.course == "Computing"
    assert stored[0]["status"] == "New"
    assert stored[0]["officer_id"] is None
    page = client.get(_path(response))
    assert b"Ada Student" in page.data
    assert b"Computing" in page.data
    assert b"Hacker" not in page.data
    assert b"Hacking" not in page.data


def test_students_cannot_see_another_students_case(client, app):
    init_db(app)
    ben = app.test_client()
    _student(client, "ada@uni.ac.uk", "Ada Student")
    _student(ben, "ben@uni.ac.uk", "Ben Student")
    ada_response = _submit(client, description="Ada needs academic support this term.")
    ben_response = _submit(
        ben, category="Financial", description="Ben needs help with a tuition payment."
    )
    ada_case, ben_case = _stored_cases(app)
    assert _path(ada_response).endswith(ada_case["reference"])
    assert _path(ben_response).endswith(ben_case["reference"])

    own = client.get(f"/cases/{ada_case['reference']}")
    assert own.status_code == 200
    assert ada_case["reference"].encode() in own.data
    assert b"Ada needs academic support this term." in own.data

    by_reference = client.get(f"/cases/{ben_case['reference']}")
    by_number = client.get(f"/cases/{ben_case['id']}")
    missing = client.get("/cases/abcdefabcdefabcd")
    assert by_reference.status_code == by_number.status_code == missing.status_code == 404
    for response in (by_reference, by_number, missing):
        assert b"Ben needs help" not in response.data
        assert b"Page not available" in response.data
        assert ben_case["reference"].encode() not in response.data

    listing = client.get("/cases")
    assert ada_case["reference"].encode() in listing.data
    assert ben_case["reference"].encode() not in listing.data
    assert listing.data.find(ada_case["reference"].encode()) != -1


def test_newest_case_is_listed_first(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    older = _submit(client, description="Older academic request for timetable help.")
    newer = _submit(client, category="Wellbeing", description="Newer wellbeing request for support.")
    older_ref = _path(older).rsplit("/", 1)[-1]
    newer_ref = _path(newer).rsplit("/", 1)[-1]
    page = client.get("/cases").get_data()
    assert page.find(newer_ref.encode()) < page.find(older_ref.encode())


def test_students_cannot_change_status_or_assignment(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    created = _submit(client)
    reference = _path(created).rsplit("/", 1)[-1]
    updated = _post(
        client,
        f"/cases/{reference}",
        {"status": "Closed", "assigned_officer_id": "1"},
        token_path="/cases/new",
    )
    assert updated.status_code == 405
    viewed = client.get(f"/cases/{reference}?status=Closed&assigned_officer_id=1")
    assert viewed.status_code == 200
    assert b"Closed" not in viewed.data
    stored = _stored_cases(app)
    assert stored[0]["status"] == "New"
    assert stored[0]["officer_id"] is None


def test_dashboard_shows_only_the_current_students_cases(client, app):
    init_db(app)
    ben = app.test_client()
    _student(client, "ada@uni.ac.uk", "Ada Student")
    _student(ben, "ben@uni.ac.uk", "Ben Student")
    ada_ref = _path(_submit(client, description="Ada needs academic support this term.")).rsplit("/", 1)[-1]
    ben_ref = _path(
        _submit(ben, category="Financial", description="Ben needs help with a tuition payment.")
    ).rsplit("/", 1)[-1]

    ada_dashboard = client.get("/dashboard/student")
    assert ada_dashboard.status_code == 200
    assert b"Welcome, Ada Student." in ada_dashboard.data
    assert ada_ref.encode() in ada_dashboard.data
    assert ben_ref.encode() not in ada_dashboard.data
    assert b"status-new" in ada_dashboard.data
    assert b"You have 1 support request." in ada_dashboard.data

    ben_dashboard = ben.get("/dashboard/student")
    assert ben_ref.encode() in ben_dashboard.data
    assert ada_ref.encode() not in ben_dashboard.data


def test_empty_dashboard_and_list(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    dashboard = client.get("/dashboard/student")
    listing = client.get("/cases")
    assert b"You have not submitted a support request yet." in dashboard.data
    assert b"You have not submitted a support request yet." in listing.data
    assert b"New request" in dashboard.data
    assert b"Welcome, Ada Student." in dashboard.data
    assert b"Open case" not in listing.data


def test_request_list_uses_a_readable_label_and_open_action(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    reference = _path(_submit(client)).rsplit("/", 1)[-1]
    listing = client.get("/cases")
    detail = client.get(f"/cases/{reference}")
    form = client.get("/cases/new")
    assert listing.status_code == detail.status_code == form.status_code == 200
    assert b"Academic support request" in listing.data
    assert b"Academic support request" in detail.data
    assert reference.encode() in listing.data
    assert f'href="/cases/{reference}"'.encode() in listing.data
    assert b"Open case" in listing.data
    assert b"Drag &amp; drop files here" in form.data or b"Drag & drop files here" in form.data
    assert b"Browse files" in form.data
    assert b"multipart/form-data" in form.data
    assert b"Internal notes" not in detail.data


def test_staff_notes_are_not_rendered(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    reference = _path(_submit(client)).rsplit("/", 1)[-1]
    with app.app_context():
        case = db.session.scalar(select(Case).where(Case.reference == reference))
        db.session.add(
            Note(
                case_id=case.id,
                author_id=case.student_id,
                body=SECRET_NOTE,
            )
        )
        db.session.commit()
    page = client.get(f"/cases/{reference}")
    assert page.status_code == 200
    assert SECRET_NOTE.encode() not in page.data
    assert b"private medical" not in page.data


def test_description_markup_is_escaped(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    description = "Please ignore <script>alert(1)</script> in this request."
    response = _submit(client, description=description)
    page = client.get(_path(response))
    assert b"<script>alert(1)</script>" not in page.data
    assert b"&lt;script&gt;" in page.data


def test_case_submission_keeps_csrf_protection(client, app):
    init_db(app)
    _student(client, "ada@uni.ac.uk", "Ada Student")
    assert app.config["WTF_CSRF_ENABLED"] is True
    assert app.config["WTF_CSRF_CHECK_DEFAULT"] is True
    response = client.post(
        "/cases/new",
        data={"category": "Academic", "description": DESCRIPTION},
    )
    assert response.status_code == 400
    assert _stored_cases(app) == []


def test_officer_cannot_submit_or_list_student_cases(client, app):
    init_db(app)
    with app.app_context():
        officer = User(
            external_id="OFF-1",
            name="Support Officer",
            email="officer@uni.ac.uk",
            course="Staff",
            role="officer",
        )
        officer.set_password(VALID_PASSWORD)
        db.session.add(officer)
        db.session.commit()
    assert _login(client, email="officer@uni.ac.uk").status_code == 302
    assert client.get("/cases/new").status_code == 403
    assert client.get("/cases").status_code == 403
    posted = _post(
        client,
        "/cases/new",
        {"category": "Academic", "description": DESCRIPTION},
        token_path="/dashboard/officer",
    )
    assert posted.status_code == 403
    assert _stored_cases(app) == []
