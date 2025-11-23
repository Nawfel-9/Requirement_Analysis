from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable

import yaml

from .config import config

try:
    import mlflow  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    mlflow = None  # type: ignore

logger = logging.getLogger(__name__)


def _iter_dvc_records(base_dir: Path) -> Iterable[dict]:
    for relative in config.dvc_tracked_artifacts:
        path = (base_dir / relative).resolve() if not relative.startswith("/") else Path(relative)
        if not path.exists():
            logger.debug("DVC file %s missing; skipping", path)
            continue
        with path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        outs = data.get("outs", [])
        if not outs:
            continue
        first = outs[0]
        yield {
            "name": Path(relative).stem,
            "path": first.get("path"),
            "hash": first.get("hash", "md5"),
            "md5": first.get("md5"),
            "size": first.get("size"),
        }


def log_ingestion_run(doc_name: str, req_count: int, artifact_path: Path) -> None:
    """Log ingestion metrics to MLflow along with DVC version metadata."""
    if not config.enable_mlflow:
        return
    if mlflow is None:
        logger.warning("MLflow not installed; skipping logging")
        return

    tracking_uri = config.mlflow_tracking_uri or "http://localhost:5000"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(config.mlflow_experiment)

    with mlflow.start_run(run_name=f"ingest:{doc_name}"):
        mlflow.log_param("document", doc_name)
        mlflow.log_metric("requirement_count", req_count)
        mlflow.log_param("storage_dir", config.storage_dir)
        if artifact_path.exists():
            mlflow.log_artifact(str(artifact_path))
        project_root = Path.cwd()
        for record in _iter_dvc_records(project_root):
            mlflow.log_dict(record, f"dvc/{record['name']}.json")

        logger.info(
            "Logged ingestion run to MLflow experiment '%s' (uri=%s)",
            config.mlflow_experiment,
            tracking_uri,
        )
