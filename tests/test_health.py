import pytest
from flask import Flask
from sqlalchemy import inspect

from app import create_app, init_db
from app.extensions import db
from app.models import AuditLog, Case, Evidence, Message, Note, User

EXPECTED_TABLES = {"users", "cases", "notes", "messages", "evidence", "audit_logs"}


def test_factory_returns_flask_app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-only-secret",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + (tmp_path / "factory.db").as_posix(),
        }
    )
    assert isinstance(application, Flask)


def test_missing_secret_key_is_rejected(tmp_path):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(
            {
                "TESTING": True,
                "SECRET_KEY": None,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///"
                + (tmp_path / "missing-secret.db").as_posix(),
            }
        )
    assert not (tmp_path / "missing-secret.db").exists()


def test_home_returns_200(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Student Support Case Management System" in response.data


def test_health_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_init_db_creates_tables_in_temporary_database(app, tmp_path):
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    assert tmp_path.as_posix() in uri
    assert not uri.replace("\\", "/").endswith("instance/sscms.db")

    init_db(app)

    with app.app_context():
        table_names = set(inspect(db.engine).get_table_names())
        mapped_models = {mapper.class_ for mapper in db.Model.registry.mappers}
        assert EXPECTED_TABLES <= table_names
        assert {User, Case, Note, Message, Evidence, AuditLog} <= mapped_models
        user = User(
            external_id="T-100",
            name="Temporary Student",
            email="temporary@example.com",
            role="student",
        )
        user.set_password("Temp-pass-1!")
        db.session.add(user)
        db.session.commit()
        stored = db.session.get(User, user.id)
        assert stored.email == "temporary@example.com"
        assert stored.check_password("Temp-pass-1!")
        assert not stored.check_password("wrong-password")
