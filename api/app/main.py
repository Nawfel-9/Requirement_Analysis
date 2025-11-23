# api/app/main.py
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .version import NAME, VERSION, BUILD
from .config import config
from .routers.ingest import router as ingest_router
from .routers.index import router as index_router
from .routers.qa import router as qa_router
from .routers.tests import router as tests_router

import os

app = FastAPI(title=NAME, version=VERSION)

app.include_router(index_router)
app.include_router(qa_router)
app.include_router(ingest_router)
app.include_router(tests_router)


@app.get("/health")
def health():
    storage_ok = os.path.isdir(config.storage_dir)
    return {"status": "ok", "storage_ready": storage_ok}

@app.get("/version")
def version():
    return {"name": NAME, "version": VERSION, "build": BUILD}

@app.get("/config")
def get_config():
    return {
        "model": config.model,
        "embed_model": config.embed_model,
        "storage_dir": config.storage_dir,
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173", "*"], # tighten later
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)