"""
Django settings for the AIRA project.

All secrets and machine-specific values come from environment variables
(or from a `.env` file next to manage.py). See `.env.example`.
"""
import importlib.util
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# ── Core ─────────────────────────────────────────────────────────────────────
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-dev-only-change-me-in-production",
)
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "aira_app",
]
if importlib.util.find_spec("sslserver"):  # `runsslserver` for HTTPS kiosks (optional)
    INSTALLED_APPS.append("sslserver")

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "aira_admin.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "aira_admin.wsgi.application"

# ── Database: MySQL by default (Q&A, inventory, placements, document records) ─
DB_ENGINE = os.environ.get("AIRA_DB_ENGINE", "mysql").lower()
if DB_ENGINE == "mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("MYSQL_DATABASE", "aira_db"),
            "USER": os.environ.get("MYSQL_USER", "root"),
            "PASSWORD": os.environ.get("MYSQL_PASSWORD", ""),
            "HOST": os.environ.get("MYSQL_HOST", "127.0.0.1"),
            "PORT": os.environ.get("MYSQL_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4"},
        }
    }
else:  # AIRA_DB_ENGINE=sqlite3 -> quick local fallback, no MySQL needed
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = False

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"

# ── Groq (LLM that formulates the final answer) ──────────────────────────────
# NOTE: Groq retired `llama-3.1-8b-instant` on 16 Aug 2026. Groq's recommended
# replacement is `openai/gpt-oss-20b`. Change GROQ_MODEL in .env to switch
# models without touching code (e.g. if your account still has Llama 3.1).
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
GROQ_URL = os.environ.get("GROQ_URL", "https://api.groq.com/openai/v1/chat/completions")
GROQ_TIMEOUT = int(os.environ.get("GROQ_TIMEOUT", "25"))

# ── ChromaDB (PDF knowledge / RAG) ───────────────────────────────────────────
_chroma_dir = Path(os.environ.get("CHROMA_DB_DIR", "chroma_db"))
CHROMA_DB_DIR = str(_chroma_dir if _chroma_dir.is_absolute() else BASE_DIR / _chroma_dir)
# "default"              -> Chroma's built-in MiniLM-L6-v2 (ONNX, downloads ~80 MB once)
# "sentence-transformer" -> needs `pip install sentence-transformers`
# "hash"                 -> offline, low-quality; only for tests / demos without internet
EMBEDDING_BACKEND = os.environ.get("EMBEDDING_BACKEND", "default").lower()
# Lower = stricter. Chunks farther than this from the question are ignored.
CHROMA_MAX_DISTANCE = float(os.environ.get("CHROMA_MAX_DISTANCE", "0.76"))
# Index uploaded PDFs in a background thread (True) or during the request (False).
AIRA_INDEX_IN_BACKGROUND = env_bool("AIRA_INDEX_IN_BACKGROUND", True)
