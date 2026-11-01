from flask import Flask

from app import create_app


def test_factory_returns_flask_app():
    application = create_app({"TESTING": True, "SECRET_KEY": "test-only-secret"})
    assert isinstance(application, Flask)


def test_home_returns_200(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Student Support Case Management System" in response.data


def test_health_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
