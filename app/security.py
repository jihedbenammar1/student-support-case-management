"""Authentication rules shared by registration and login."""

import re
from urllib.parse import urlparse

from flask import session
from flask_login import login_user

PUBLIC_REGISTRATION_ROLE = "student"
_UPPER = re.compile(r"[A-Z]")
_LOWER = re.compile(r"[a-z]")
_DIGIT = re.compile(r"\d")
_SPECIAL = re.compile(r"[^A-Za-z0-9]")


def normalize_email(email):
    """Strip surrounding whitespace and compare emails case-insensitively."""
    if not isinstance(email, str):
        raise ValueError("Email is required.")
    normalized = email.strip().lower()
    if not normalized:
        raise ValueError("Email is required.")
    return normalized


def validate_assigned_role(role, *, public_registration=False):
    """Reject any role outside ROLES. Public registration can create students only."""
    from app.models import ROLES

    if role not in ROLES:
        allowed = ", ".join(ROLES)
        raise ValueError(f"Role must be one of: {allowed}.")
    if public_registration and role != PUBLIC_REGISTRATION_ROLE:
        raise ValueError("Public registration can only create student accounts.")
    return role


def password_errors(password):
    """Return human-readable policy failures. An empty list means the password is acceptable."""
    if not isinstance(password, str):
        return ["Password must be at least 12 characters."]
    errors = []
    if len(password) < 12:
        errors.append("Password must be at least 12 characters.")
    if _UPPER.search(password) is None:
        errors.append("Password must include an uppercase letter.")
    if _LOWER.search(password) is None:
        errors.append("Password must include a lowercase letter.")
    if _DIGIT.search(password) is None:
        errors.append("Password must include a digit.")
    if _SPECIAL.search(password) is None:
        errors.append("Password must include a special character.")
    return errors


def safe_redirect_target(target, host):
    """Return a path on this host, or None when the target could leave the site."""
    if not isinstance(target, str) or not isinstance(host, str) or not host:
        return None
    candidate = target.strip()
    if not candidate or any(char in candidate for char in "\\\r\n\x00"):
        return None
    parsed = urlparse(candidate)
    if parsed.scheme or parsed.netloc:
        if parsed.scheme not in {"http", "https"} or "@" in parsed.netloc:
            return None
        if parsed.netloc.lower() != host.lower():
            return None
        path = parsed.path or "/"
    else:
        if not candidate.startswith("/") or candidate.startswith("//"):
            return None
        path = parsed.path or "/"
    if not path.startswith("/") or path.startswith("//"):
        return None
    if "%2f" in path.lower() or "%5c" in path.lower():
        return None
    if parsed.query:
        return path + "?" + parsed.query
    return path


def start_authenticated_session(user):
    """Start a 30-minute inactivity session without a persistent remember-me cookie."""
    logged_in = login_user(user, remember=False)
    if not logged_in:
        return False
    session.permanent = True
    session.pop("_remember", None)
    session.pop("_remember_seconds", None)
    return True
