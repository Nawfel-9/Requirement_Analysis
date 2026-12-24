"""Settings, read from the environment or from the .env file of the project."""
import os
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv

PROJECT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT / ".env")


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is missing. Copy .env.example to .env and fill it in.")
    return value


JWT_SECRET = required("SUPABASE_JWT_SECRET")
# One or two keys. With two, the requests are shared between them.
MISTRAL_API_KEYS = [required("MISTRAL_API_KEY")] + [key for key in [os.getenv("MISTRAL_API_KEY_2", "").strip()] if key]
MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
EMBED_MODEL = "mistral-embed"

DATABASE_URL = "postgresql+asyncpg://{}:{}@{}:{}/{}".format(
    quote(os.getenv("SUPABASE_DB_USER", "postgres"), safe=""),
    quote(os.getenv("SUPABASE_DB_PASSWORD", "postgres"), safe=""),
    os.getenv("SUPABASE_DB_HOST", "localhost"),
    os.getenv("SUPABASE_DB_PORT", "5432"),
    os.getenv("SUPABASE_DB_NAME", "postgres"),
)

CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")

# ID patterns and keywords. In Docker, the assets folder is mounted at STORAGE_DIR.
_storage = Path(os.getenv("STORAGE_DIR", "/data"))
ASSETS = _storage if (_storage / "id_patterns.yaml").exists() else PROJECT / "assets"
LEXICON_FILE = os.getenv("LEXICON_FILE", "automotive_types.yaml")
