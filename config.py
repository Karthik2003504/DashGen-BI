import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    # --- Core Flask / session ---
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-this-in-production")
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # --- Database (SQL, SQLite by default - point DATABASE_URL elsewhere for MySQL/Postgres) ---
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'dashgen.db')}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- File uploads (data files attached in chat) ---
    MAX_CONTENT_LENGTH = 15 * 1024 * 1024  # 15 MB
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")

    # --- Hoster (platform admin) login ---
    # NOTE: for a real deployment, move this to a securely managed secret store
    # and consider hashing it rather than comparing plain text.
    HOSTER_EMAIL = os.environ.get("HOSTER_EMAIL", "karthik.km2003@gmail.com")
    HOSTER_PASSWORD = os.environ.get("HOSTER_PASSWORD", "Kk@@2003")

    # --- API key encryption at rest ---
    FERNET_KEY_FILE = os.path.join(BASE_DIR, "instance", "secret.key")

    # --- AI provider model identifiers (override in .env as providers update their lineups) ---
    CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
