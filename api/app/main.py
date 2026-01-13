# api/app/main.py
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from .version import NAME, VERSION, BUILD
from .config import config
from .routers.ingest import router as ingest_router
from .routers.index import router as index_router
from .routers.qa import router as qa_router
from .routers.tests import router as tests_router, generate_router as tests_generate_router
from .routers.conversations import router as conversations_router
from .database import init_db, close_db

import os
import httpx


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifecycle manager for FastAPI application.
    Handles startup and shutdown events.
    """
    print(f"🚀 Starting {NAME} v{VERSION} ({BUILD})")
    
    # Startup validations
    print("⏳ Running startup validations...")
    
    # 1. Initialize database
    try:
        await init_db()
    except Exception as e:
        print(f"❌ Database initialization failed: {e}")
        raise
    
    # 2. Validate MLflow connectivity (optional)
    if config.enable_mlflow:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{config.mlflow_tracking_uri}/health", timeout=5.0)
                if response.status_code == 200:
                    print(f"✅ MLflow server accessible at {config.mlflow_tracking_uri}")
                else:
                    raise ConnectionError(f"MLflow health check failed with status {response.status_code}")
        except Exception as e:
            print(f"⚠️  Warning: MLflow validation failed: {e}")
            print(f"   MLflow telemetry will be disabled")
    else:
        print("ℹ️  MLflow telemetry disabled (ENABLE_MLFLOW=false)")
    
    
    # 3. Validate DVC setup (check if .dvc directory exists)
    if os.path.exists(".dvc"):
        print("✅ DVC initialized")
    else:
        print("⚠️  Warning: DVC not initialized (.dvc directory not found)")
        print("   Run 'dvc init' to enable artifact tracking")
    
    print("✅ All startup validations passed")
    
    yield  # Application runs here
    
    # Shutdown
    print("🛑 Shutting down application...")
    await close_db()
    print("👋 Shutdown complete")



app = FastAPI(
    title=NAME, 
    version=VERSION,
    lifespan=lifespan
)

# ===== CORS middleware MUST be added BEFORE routers =====
allowed_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")
print(f"🔒 CORS allowed origins: {allowed_origins}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
    max_age=3600,
)

# Include routers AFTER CORS middleware
app.include_router(conversations_router)
app.include_router(index_router)
app.include_router(qa_router)
app.include_router(ingest_router)
app.include_router(tests_router)  # New /tests endpoints
app.include_router(tests_generate_router)  # Backward compatible /generate-tests endpoints



@app.get("/health")
async def health():
    """Health check endpoint with database status."""
    from .database import engine
    
    db_status = "connected" if engine else "not_initialized"
    
    return {
        "status": "ok",
        "database": db_status,
        "mlflow_uri": config.mlflow_tracking_uri,
        "version": VERSION
    }


@app.get("/version")
def version():
    return {"name": NAME, "version": VERSION, "build": BUILD}


@app.get("/config")
def get_config():
    """Return non-sensitive configuration."""
    return {
        "model": config.mistral_model,
        "embed_model": config.embed_model,
        "storage_dir": config.storage_dir,
        "mlflow_experiment": config.mlflow_experiment,
    }
