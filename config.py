import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()  # reads the .env file


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")

    # Which database to use. .env sets it to MySQL (XAMPP);
    # without .env the app falls back to a local SQLite file.
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///scholarship.db")

    # MySQL closes connections that sit idle. These two options check a connection
    # before using it and replace old ones, so pages do not fail after a quiet hour.
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # ---- Cookies ----
    # Secure=True sends a cookie only over https. Local development uses plain http,
    # so it stays off here. Put COOKIE_SECURE=1 in .env once the site runs on https.
    COOKIE_SECURE = os.getenv("COOKIE_SECURE") == "1"

    # Session cookie: keeps the student logged in while the browser stays open.
    SESSION_COOKIE_HTTPONLY = True      # JavaScript on the page cannot read it
    SESSION_COOKIE_SAMESITE = "Lax"     # not sent along with requests started by other sites
    SESSION_COOKIE_SECURE = COOKIE_SECURE

    # "Remember me" cookie: logs the student in again after the browser was closed.
    REMEMBER_COOKIE_DURATION = timedelta(days=30)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = COOKIE_SECURE
    