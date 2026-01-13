# api/app/config.py
from pydantic import BaseModel, field_validator
import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root
env_path = Path(__file__).parent.parent.parent / ".env"
load_dotenv(env_path)


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if raw is None:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


class AppConfig(BaseModel):
    # Mistral Configuration
    mistral_api_key: str | None = os.getenv("MISTRAL_API_KEY")
    mistral_api_key_2: str | None = os.getenv("MISTRAL_API_KEY_2")  # Second key for load balancing
    mistral_model: str = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
    embed_model: str = "mistral-embed"
    
    # General Configuration
    storage_dir: str = os.getenv("STORAGE_DIR", "/data")
    lexicon_file: str = os.getenv("LEXICON_FILE", "automotive_types.yaml")
    
    # Database Configuration (Supabase Cloud)
    supabase_url: str = os.getenv("SUPABASE_URL", "https://YOUR_PROJECT_ID.supabase.co")
    supabase_jwt_secret: str | None = os.getenv("SUPABASE_JWT_SECRET")
    supabase_service_role_key: str | None = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    
    database_host: str = os.getenv("SUPABASE_DB_HOST", "db.YOUR_PROJECT_ID.supabase.co")
    database_port: str = os.getenv("SUPABASE_DB_PORT", "5432")
    database_name: str = os.getenv("SUPABASE_DB_NAME", "postgres")
    database_user: str = os.getenv("SUPABASE_DB_USER", "postgres")
    database_password: str = os.getenv("SUPABASE_DB_PASSWORD", "postgres")
    
    # MLflow Configuration (OPTIONAL for testing)
    enable_mlflow: bool = _env_bool("ENABLE_MLFLOW", False)
    mlflow_tracking_uri: str = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
    mlflow_experiment: str = os.getenv("MLFLOW_EXPERIMENT", "requirements")
    
    # DVC Configuration
    dvc_tracked_artifacts: list[str] = _env_list(
        "DVC_TRACKED_ARTIFACTS",
        ["assets/reqs.jsonl.dvc", "assets/tests.jsonl.dvc"],
    )
    
    @field_validator("supabase_jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, v: str | None) -> str:
        """Supabase JWT secret is mandatory for authentication."""
        if not v or v.strip() == "":
            raise ValueError(
                "SUPABASE_JWT_SECRET is required for authentication. "
                "Find it in your Supabase project settings."
            )
        return v

    @field_validator("mistral_api_key")
    @classmethod
    def validate_api_key(cls, v: str | None) -> str:
        """Mistral API key is mandatory."""
        if not v or v.strip() == "":
            if os.getenv("SKIP_CONFIG_VALIDATION"): 
                return v or ""
            raise ValueError("MISTRAL_API_KEY not set in environment")
        return v
    
    def get_mistral_api_keys(self) -> list[str]:
        """Get all configured Mistral API keys for load balancing."""
        keys = []
        if self.mistral_api_key:
            keys.append(self.mistral_api_key)
        if self.mistral_api_key_2:
            keys.append(self.mistral_api_key_2)
        return keys


config = AppConfig()
