import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


class Config:
    """Runtime settings. Secrets come from the environment, never from this file."""

    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///instance/sscms.db"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", "uploads")
    # The file limit is the number of bytes read from the upload stream.
    # The request limit is larger so one 5 MiB file can fit in a multipart body.
    # An environment value must not lower the request limit back to exactly 5 MiB.
    MAX_EVIDENCE_BYTES = 5 * 1024 * 1024
    MAX_UPLOAD_OVERHEAD_BYTES = 64 * 1024
    # Default request cap: one evidence file plus multipart overhead.
    # The standalone evidence route keeps this limit.
    MAX_CONTENT_LENGTH = MAX_EVIDENCE_BYTES + MAX_UPLOAD_OVERHEAD_BYTES
    MAX_EVIDENCE_FILES = 5
    # Case creation may include up to five files. Only that POST uses this cap.
    MAX_CASE_SUBMISSION_BYTES = (
        MAX_EVIDENCE_FILES * MAX_EVIDENCE_BYTES
        + MAX_EVIDENCE_FILES * MAX_UPLOAD_OVERHEAD_BYTES
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Leave this off for local HTTP. Set SESSION_COOKIE_SECURE=1 only behind HTTPS.
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    # Sliding timeout for a permanent session. Remember-me cookies are not used.
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    SESSION_REFRESH_EACH_REQUEST = True
    # Staff-note encryption key. Placeholder only in .env.example; never commit a real key.
    NOTES_FERNET_KEY = os.environ.get("NOTES_FERNET_KEY")
    # Message encryption key. Separate from the staff-note key. Placeholder only.
    MESSAGES_FERNET_KEY = os.environ.get("MESSAGES_FERNET_KEY")
    # Login throttling is enabled outside tests.
    RATELIMIT_ENABLED = os.environ.get("RATELIMIT_ENABLED", "1") == "1"
    LOGIN_RATE_LIMIT = "5 per minute"
