import os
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
    