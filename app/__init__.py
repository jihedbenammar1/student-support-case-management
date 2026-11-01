import os

from flask import Flask

from app.config import Config


def create_app(test_config=None):
    """Application factory. Later stages register database, auth, and blueprints here."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        # A missing key must fail closed once sessions exist. The home page can still render.
        app.config["SECRET_KEY"] = None

    os.makedirs(app.instance_path, exist_ok=True)

    from app.routes.main import bp as main_bp

    app.register_blueprint(main_bp)
    return app
