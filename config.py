import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "local-development-only-change-this-before-deployment"
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "sqlite:///" + str(BASE_DIR / "instance" / "film_portal.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
    REMEMBER_COOKIE_HTTPONLY = True
    WTF_CSRF_TIME_LIMIT = 3600
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", str(BASE_DIR / "uploads" / "assets"))
    ENVIRONMENT = os.environ.get("FLASK_ENV", "development")

    @classmethod
    def validate(cls):
        if cls.ENVIRONMENT == "production":
            if not os.environ.get("SECRET_KEY"):
                raise RuntimeError("SECRET_KEY must be configured in production.")
            if not os.environ.get("DATABASE_URL"):
                raise RuntimeError("DATABASE_URL must be configured in production.")
