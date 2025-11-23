# api/app/config.py
from pydantic import BaseModel
import os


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
    model: str = os.getenv("MODEL", "llama3.1:8b")
    embed_model: str = os.getenv("EMBED_MODEL", "nomic-embed-text")
    storage_dir: str = os.getenv("STORAGE_DIR", "/data")
    lexicon_file: str = os.getenv("LEXICON_FILE", "automotive_types.yaml")
    enable_mlflow: bool = _env_bool("ENABLE_MLFLOW", False)
    mlflow_tracking_uri: str | None = os.getenv("MLFLOW_TRACKING_URI")
    mlflow_experiment: str = os.getenv("MLFLOW_EXPERIMENT", "requirements")
    dvc_tracked_artifacts: list[str] = _env_list(
        "DVC_TRACKED_ARTIFACTS",
        ["assets/reqs.jsonl.dvc", "assets/tests.jsonl.dvc"],
    )


config = AppConfig()
