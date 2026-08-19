import os
from dotenv import load_dotenv

load_dotenv()

_BASE = os.path.abspath(os.path.dirname(__file__))
_INSTANCE = os.path.join(_BASE, "instance")
os.makedirs(_INSTANCE, exist_ok=True)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        "sqlite:///" + os.path.join(_INSTANCE, "market.db"),
    )
    if SQLALCHEMY_DATABASE_URI.startswith("postgres://"):
        SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI.replace(
            "postgres://", "postgresql://", 1
        )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "")
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
    ONESIGNAL_APP_ID = os.getenv("ONESIGNAL_APP_ID", "")
    ONESIGNAL_REST_API_KEY = os.getenv("ONESIGNAL_REST_API_KEY", "")
    SITE_NAME = os.getenv("SITE_NAME", "Moju Deals")
    SITE_URL = os.getenv("SITE_URL", "")
    DEFAULT_LANG = os.getenv("DEFAULT_LANG", "en")
    BABEL_DEFAULT_LOCALE = "ar"
    BABEL_SUPPORTED_LOCALES = ["ar", "en"]
    UPLOAD_FOLDER = os.path.join(_BASE, "static", "uploads")
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
