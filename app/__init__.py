import os
from datetime import datetime

from flask import Flask, render_template, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from flask_login import current_user
from sqlalchemy import text

from app.config import Config
from app.extensions import csrf, db, limiter, login_manager

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
_INSTANCE_PATH = os.path.join(_PROJECT_ROOT, "instance")
# These headers are safe on local HTTP. They do not enable HSTS or the Secure
# cookie flag. A production deployment needs HTTPS and SESSION_COOKIE_SECURE=1.
_SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    (
        "Content-Security-Policy",
        "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    ),
)


def create_app(test_config=None):
    """Build the application and attach the existing extensions.

    Database tables are not created here. Call init_db() inside an application
    context when the configured database should be created and opened.
    """
    app = Flask(__name__, instance_path=_INSTANCE_PATH)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY is not set. Set it in the environment, or pass SECRET_KEY "
            "in the application configuration. Tests must supply their own secret."
        )

    os.makedirs(app.instance_path, exist_ok=True)
    app.config["SQLALCHEMY_DATABASE_URI"] = _resolve_sqlite_uri(
        app.config["SQLALCHEMY_DATABASE_URI"], app.instance_path
    )
    from app.files import resolve_upload_folder

    app.config["UPLOAD_FOLDER"] = resolve_upload_folder(
        app.config.get("UPLOAD_FOLDER"), _PROJECT_ROOT
    )

    db.init_app(app)
    login_manager.init_app(app)

    @app.before_request
    def allow_combined_case_submission():
        # CSRF reads the multipart body. Raise the cap before that read, and
        # only for the combined student submission. Every other route keeps
        # MAX_CONTENT_LENGTH, including the later one-file evidence upload.
        if request.endpoint == "cases.create_case" and request.method == "POST":
            request.max_content_length = app.config["MAX_CASE_SUBMISSION_BYTES"]

    csrf.init_app(app)
    limiter.init_app(app)
    login_manager.user_loader(_load_user)

    # Importing the model classes registers their tables on the SQLAlchemy metadata.
    # This import must not be written as "import app.models": that would replace
    # the Flask instance stored in the local name "app".
    from app.models import AuditLog, Case, Evidence, Message, Note, User

    _registered_models = (User, Case, Note, Message, Evidence, AuditLog)

    from app.cli import register_cli
    from app.routes.admin import bp as admin_bp
    from app.routes.auth import bp as auth_bp
    from app.routes.cases import bp as cases_bp
    from app.routes.dashboards import bp as dashboards_bp
    from app.routes.main import bp as main_bp
    from app.routes.officer import bp as officer_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(cases_bp)
    app.register_blueprint(dashboards_bp)
    app.register_blueprint(officer_bp)
    app.register_blueprint(admin_bp)
    register_cli(app)

    @app.template_filter("support_datetime")
    def support_datetime(value):
        if isinstance(value, datetime):
            return value.strftime("%d %b %Y, %H:%M UTC")
        return "" if value is None else value

    @app.template_filter("file_size")
    def file_size(value):
        if not isinstance(value, int) or value < 0:
            return ""
        if value < 1024:
            return f"{value} bytes"
        if value < 1024 * 1024:
            return f"{value / 1024:.1f} KB"
        return f"{value / (1024 * 1024):.1f} MB"

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("not_found.html"), 404

    @app.errorhandler(RequestEntityTooLarge)
    def request_too_large(_error):
        return render_template("request_too_large.html"), 413

    @app.errorhandler(429)
    def too_many_requests(_error):
        return render_template("too_many_requests.html"), 429

    @app.after_request
    def add_security_headers(response):
        for name, value in _SECURITY_HEADERS:
            response.headers[name] = value
        return response

    @app.before_request
    def refresh_authenticated_session():
        # An authenticated session expires after 30 minutes without a request.
        # This does not set a persistent remember-me cookie.
        if current_user.is_authenticated:
            session.permanent = True
            session.modified = True

    @app.cli.command("init-db")
    def init_db_command():
        """Create the SQLite tables for the registered models."""
        init_db(app)
        print("Database initialised.")

    return app


def init_db(app):
    """Create every registered table and open the configured database."""
    with app.app_context():
        db.create_all()
        with db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))


def _load_user(user_id):
    from app.models import User

    if isinstance(user_id, bool):
        return None
    try:
        primary_key = int(user_id)
    except (TypeError, ValueError):
        return None
    user = db.session.get(User, primary_key)
    if user is None or not user.is_active:
        return None
    return user


def _resolve_sqlite_uri(uri, instance_path):
    """Place a relative SQLite file inside the Flask instance directory.

    Absolute URIs and in-memory databases are left unchanged so tests can
    point at a temporary file without touching the development database.
    """
    prefix = "sqlite:///"
    if not uri.startswith(prefix):
        return uri
    path = uri[len(prefix) :]
    if path in {":memory:", ""} or os.path.isabs(path):
        return uri
    relative = path.replace("\\", "/")
    if relative.startswith("instance/"):
        relative = relative[len("instance/") :]
    absolute = os.path.join(instance_path, relative)
    return prefix + absolute.replace("\\", "/")
