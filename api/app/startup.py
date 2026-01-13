# api/app/startup.py
"""
Startup validation utilities for the Requirements Engineering platform.
Validates all mandatory dependencies before application starts.
"""
import os
import httpx
import subprocess
from pathlib import Path

from .config import config


class StartupValidationError(Exception):
    """Raised when a mandatory startup validation fails."""
    pass


async def validate_mlflow() -> None:
    """
    Validate MLflow server connectivity.
    MLflow is mandatory for telemetry tracking.
    
    Raises:
        StartupValidationError: If MLflow is not accessible
    """
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{config.mlflow_tracking_uri}/health",
                timeout=5.0
            )
            
            if response.status_code != 200:
                raise StartupValidationError(
                    f"MLflow health check failed with status {response.status_code}. "
                    f"Ensure MLflow server is running at {config.mlflow_tracking_uri}"
                )
            
            print(f"✅ MLflow server accessible at {config.mlflow_tracking_uri}")
    
    except httpx.RequestError as e:
        raise StartupValidationError(
            f"Cannot connect to MLflow server at {config.mlflow_tracking_uri}: {e}\n"
            "MLflow telemetry is mandatory. Start MLflow with: mlflow server --host 0.0.0.0 --port 5000"
        )


    # MLflow (mandatory)
    await validate_mlflow()
    
    print("✅ All startup validations passed")
