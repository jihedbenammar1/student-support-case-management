import os
from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app import _load_user, init_db
from app.access import get_case_for_current_user
from app.models import Case, User
from app.security import (
    normalize_email,
    password_errors,
    start_authenticated_session,
    validate_assigned_role,
)

VALID_PASSWORD = "Student-pass-1!"


def _user(external_id, email, role="student", active=True):
    user = User(
        external_id=external_id,
        name="Test User",
        email=email,
        role=role,
        active=active,
    )
    user.set_password(VALID_PASSWORD)
    return user


def test_user_loader_returns_active_user_and_hides_missing_or_inactive(app):
    init_db(app)
    with app.app_context():
        active = _user("S1", "active@uni.ac.uk")
        inactive = _user("S2", "inactive@uni.ac.uk", active=False)
        db_add(active, inactive)
        assert _load_user(str(active.id)).email == "active@uni.ac.uk"
        assert _load_user(active.id).id == active.id
        assert _load_user(inactive.id) is None
        assert _load_user(99999) is None


def test_user_loader_rejects_invalid_session_ids(app):
    init_db(app)
    with app.app_context():
        for invalid_id in ("abc", "", None, "1.5", True, object()):
            assert _load_user(invalid_id) is None


def test_only_defined_roles_can_be_assigned():
    assert validate_assigned_role("student") == "student"
    assert validate_assigned_role("officer") == "officer"
    assert validate_assigned_role("admin") == "admin"
    with pytest.raises(ValueError, match="Role must be one of"):
        validate_assigned_role("Student")
    with pytest.raises(ValueError, match="Role must be one of"):
        validate_assigned_role("superuser")


def test_public_registration_allows_students_only():
    assert validate_assigned_role("student", public_registration=True) == "student"
    with pytest.raises(ValueError, match="student accounts"):
        validate_assigned_role("officer", public_registration=True)
    with pytest.raises(ValueError, match="student accounts"):
        validate_assigned_role("admin", public_registration=True)


def test_model_rejects_unsupported_role(app):
    init_db(app)
    with app.app_context():
        with pytest.raises(ValueError, match="Role must be one of"):
            User(
                external_id="S3",
                name="Bad Role",
                email="bad-role@uni.ac.uk",
                role="superuser",
            )


def test_email_is_normalised_and_unique(app):
    assert normalize_email("  Student@Uni.AC.UK ") == "student@uni.ac.uk"
    with pytest.raises(ValueError, match="Email is required"):
        normalize_email("   ")
    init_db(app)
    with app.app_context():
        first = _user("S4", "  Student@Uni.AC.UK ")
        db_add(first)
        assert first.email == "student@uni.ac.uk"
        duplicate = _user("S5", "student@uni.ac.uk")
        from app.extensions import db

        db.session.add(duplicate)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_password_policy_reports_each_missing_rule():
    assert password_errors(VALID_PASSWORD) == []
    assert "at least 12 characters" in " ".join(password_errors("Aa1!short"))
    assert "uppercase" in " ".join(password_errors("student-pass-1!"))
    assert "lowercase" in " ".join(password_errors("STUDENT-PASS-1!"))
    assert "digit" in " ".join(password_errors("Student-pass-!!"))
    assert "special character" in " ".join(password_errors("Studentpass12"))
    assert password_errors(None) == ["Password must be at least 12 characters."]


def test_set_password_stores_a_hash_and_rejects_weak_passwords(app):
    init_db(app)
    with app.app_context():
        user = _user("S6", "hash@uni.ac.uk")
        assert user.password_hash != VALID_PASSWORD
        assert VALID_PASSWORD not in user.password_hash
        assert user.check_password(VALID_PASSWORD)
        with pytest.raises(ValueError, match="uppercase"):
            user.set_password("student-pass-1!")


def test_anonymous_case_access_returns_none(app):
    init_db(app)
    with app.app_context():
        student = _user("S7", "owner@uni.ac.uk")
        from app.extensions import db

        db.session.add(student)
        db.session.flush()
        case = Case(
            student_id=student.id,
            category="Wellbeing",
            description="Private support request",
            status="New",
        )
        db.session.add(case)
        db.session.commit()
        case_id = case.id
    with app.test_request_context():
        assert get_case_for_current_user(case_id) is None
        assert get_case_for_current_user(99999) is None
        assert get_case_for_current_user("not-a-number") is None


def test_authorised_roles_can_still_read_their_cases(app):
    init_db(app)
    with app.app_context():
        student = _user("S8", "student@uni.ac.uk")
        other = _user("S9", "other@uni.ac.uk")
        officer = _user("ST1", "officer@uni.ac.uk", role="officer")
        admin = _user("AD1", "admin@uni.ac.uk", role="admin")
        from app.extensions import db

        db.session.add_all([student, other, officer, admin])
        db.session.flush()
        own_case = Case(
            student_id=student.id,
            category="Academic",
            description="Own case",
            status="New",
            assigned_officer_id=officer.id,
        )
        other_case = Case(
            student_id=other.id,
            category="Financial",
            description="Someone else's case",
            status="New",
        )
        db.session.add_all([own_case, other_case])
        db.session.commit()
        own_id, other_id = own_case.id, other_case.id
        for person in (student, officer, admin):
            person.id
            person.role
            person.active
        people = {
            "student": student,
            "officer": officer,
            "admin": admin,
        }
    with app.test_request_context():
        assert start_authenticated_session(people["student"]) is True
        assert "_remember" not in session_keys()
        assert get_case_for_current_user(own_id).id == own_id
        assert get_case_for_current_user(other_id) is None
    with app.test_request_context():
        assert start_authenticated_session(people["officer"]) is True
        assert get_case_for_current_user(own_id).id == own_id
        assert get_case_for_current_user(other_id) is None
    with app.test_request_context():
        assert start_authenticated_session(people["admin"]) is True
        assert get_case_for_current_user(own_id).id == own_id
        assert get_case_for_current_user(other_id).id == other_id


def test_session_timeout_is_thirty_minutes_without_secure_cookie_by_default(app):
    assert app.config["PERMANENT_SESSION_LIFETIME"] == timedelta(minutes=30)
    assert app.config["SESSION_REFRESH_EACH_REQUEST"] is True
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["SESSION_COOKIE_SECURE"] == (
        os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    )


def db_add(*users):
    from app.extensions import db

    db.session.add_all(users)
    db.session.commit()


def session_keys():
    from flask import session

    return set(session.keys())
