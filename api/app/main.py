from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .config import CORS_ORIGINS
from .database import engine
from .routers import conversations, index, ingest, qa, tests


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Stop now with a clear error if the database cannot be reached.
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    yield
    await engine.dispose()


app = FastAPI(title="ReqAI", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
)
for module in (conversations, index, ingest, qa, tests):
    app.include_router(module.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": app.version}
