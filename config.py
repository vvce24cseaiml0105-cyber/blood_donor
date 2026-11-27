"""
Environment-based configuration for the Online Blood Donor Finder.

All secrets (database password, secret key, admin password) are read from
environment variables or a local `.env` file. Nothing sensitive is hardcoded,
so the same code runs locally, on EC2, and behind an AWS Application Load
Balancer simply by changing environment variables.
"""
import os
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class Config:
    # --- Flask / security -------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY")
    # Firebase Hosting forwards ONLY a cookie named "__session" to Cloud Run,
    # so production on Firebase sets SESSION_COOKIE_NAME=__session.
    SESSION_COOKIE_NAME = os.environ.get("SESSION_COOKIE_NAME", "bdf_session")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)  # True once served over HTTPS
    PERMANENT_SESSION_LIFETIME = timedelta(hours=int(os.environ.get("SESSION_HOURS", 2)))
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 7200
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024  # 1 MB – forms only, no uploads

    # Set to true when running behind Nginx / an AWS Application Load Balancer
    BEHIND_PROXY = _bool("BEHIND_PROXY", False)

    # --- Database (local MySQL or Amazon RDS) -----------------------------
    DB_HOST = os.environ.get("DB_HOST", "localhost")
    DB_PORT = int(os.environ.get("DB_PORT", 3306))
    DB_USER = os.environ.get("DB_USER", "root")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
    DB_NAME = os.environ.get("DB_NAME", "blood_donor_finder")
    DB_SSL_CA = os.environ.get("DB_SSL_CA")  # path to RDS CA bundle (optional)
    # Google Cloud SQL from Cloud Run: /cloudsql/<project>:<region>:<instance> (optional)
    DB_SOCKET = os.environ.get("DB_SOCKET")

    # --- Initial administrator (created by `flask init-db`) ----------------
    ADMIN_NAME = os.environ.get("ADMIN_NAME", "Platform Administrator")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@blooddonorfinder.local")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

    # --- App behaviour ----------------------------------------------------
    SEARCH_RESULT_LIMIT = 60
    ADMIN_PAGE_SIZE = 15


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-secret-key-not-for-production"
    DB_NAME = os.environ.get("TEST_DB_NAME", "blood_donor_finder_test")
    ADMIN_EMAIL = "admin@test.local"
    ADMIN_PASSWORD = "AdminTest123"


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
