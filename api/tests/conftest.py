# api/tests/conftest.py
"""
Fixtures for the tests. No API key and no network are needed.

By default the tests run on an in-memory SQLite database. Vector search needs PostgreSQL
with pgvector: set TEST_DATABASE_URL (postgresql+asyncpg://...) to an EMPTY, throwaway
database to run every test there, on the schema built by the files in migrations/.
"""
import hashlib
import json
import os
import re
from pathlib import Path
from typing import AsyncGenerator
from uuid import UUID, uuid4

# The application reads its settings when it is imported
os.environ["SUPABASE_JWT_SECRET"] = "test-secret-key-with-at-least-32-chars"
os.environ["MISTRAL_API_KEY"] = "not-a-real-key"
os.environ["MISTRAL_API_KEY_2"] = ""

import jwt
import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool, StaticPool

from app import database
from app.database import Base, get_db
from app.main import app
from app.models import Conversation

POSTGRES_URL = os.getenv("TEST_DATABASE_URL")
MIGRATIONS = Path(__file__).parents[1] / "migrations"

needs_postgres = pytest.mark.skipif(not POSTGRES_URL, reason="needs TEST_DATABASE_URL (PostgreSQL with pgvector)")

# The parts of Supabase that the migrations refer to
SUPABASE_STUB = """
DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;
CREATE SCHEMA IF NOT EXISTS auth;
CREATE TABLE IF NOT EXISTS auth.users (id UUID PRIMARY KEY);
CREATE OR REPLACE FUNCTION auth.uid() RETURNS UUID AS $$ SELECT NULL::uuid $$ LANGUAGE sql;
"""


@pytest_asyncio.fixture
async def test_engine():
    """A database with an empty schema."""
    if POSTGRES_URL:
        engine = create_async_engine(POSTGRES_URL, poolclass=NullPool)
        async with engine.connect() as conn:
            raw = (await conn.get_raw_connection()).driver_connection
            await raw.execute(SUPABASE_STUB)
            for path in sorted(MIGRATIONS.glob("*.sql")):
                await raw.execute(path.read_text(encoding="utf-8"))
            # Users live in Supabase Auth, which the tests do not have
            await raw.execute("ALTER TABLE conversations DROP CONSTRAINT conversations_user_id_fkey")
    else:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def test_db(test_engine, monkeypatch) -> AsyncGenerator[AsyncSession, None]:
    """A database session. Background tasks open their own on the same database."""
    session_factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(database, "AsyncSessionLocal", session_factory)
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(test_db, tmp_path, monkeypatch):
    """A client for the application. Requests go through the real authentication."""
    from app.config import config

    async def override_get_db():
        yield test_db

    monkeypatch.setattr(config, "storage_dir", str(tmp_path))
    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


def token_for(user_id: str) -> dict:
    """Authorization header with a valid token for this user."""
    token = jwt.encode(
        {"sub": user_id, "aud": "authenticated", "email": "test@example.com"},
        os.environ["SUPABASE_JWT_SECRET"], algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def mock_user():
    return {"user_id": str(uuid4()), "email": "test@example.com", "role": "authenticated"}


@pytest.fixture
def auth_headers(mock_user):
    return token_for(mock_user["user_id"])


@pytest.fixture
def other_headers():
    """A second user, who must never see the data of the first."""
    return token_for(str(uuid4()))


@pytest_asyncio.fixture
async def test_conversation(test_db, mock_user):
    """Create a test conversation."""
    conversation = Conversation(
        user_id=UUID(mock_user["user_id"]),
        title="Test Conversation",
        ready=True
    )
    test_db.add(conversation)
    await test_db.commit()
    await test_db.refresh(conversation)
    return conversation


class FakeLLM:
    """Replaces Mistral. Texts that share words get similar embeddings."""

    def __init__(self):
        self.prompts = []

    async def embed(self, text):
        vector = np.zeros(1024)
        for word in re.findall(r"[a-z]{3,}", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 1024] += 1
        if not vector.any():
            vector[0] = 1
        return {"embedding": (vector / np.linalg.norm(vector)).tolist()}

    async def generate(self, prompt, stream=False, **kwargs):
        self.prompts.append(prompt)
        if stream:
            async def tokens():
                for token in ("Based on ", "the requirements, ", "see [REQ-001]."):
                    yield token
            return tokens()
        if "relevance judge" in prompt:
            return {"response": "no scores"}
        if "test engineer" in prompt:
            return {"response": json.dumps([{"title": "Check it", "steps": ["Do it"], "expected": "Done"}])}
        return {"response": "{}"}


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr("app.llm_client.get_llm_client", lambda: llm)
    monkeypatch.setattr("app.routers.qa.get_llm_client", lambda: llm)
    return llm


@pytest.fixture
def sample_pdf_content():
    """Sample PDF text content for testing ingestion."""
    return """
    REQ-001: The system shall provide user authentication.
    REQ-002: The system should support PDF file uploads.
    REQ-003: Performance must be maintained under 200ms response time.
    """


@pytest.fixture
def sample_requirements():
    """Sample requirements data for testing."""
    return [
        {
            "id": "REQ-001",
            "title": "REQ-001",
            "text": "The system shall provide user authentication.",
            "rtype_primary": "functional",
            "rtypes": ["functional"],
            "priority": "must",
            "anchors": [{"kind": "page", "value": 1}]
        },
        {
            "id": "REQ-002",
            "title": "REQ-002",
            "text": "The system should support PDF file uploads.",
            "rtype_primary": "functional",
            "rtypes": ["functional"],
            "priority": "should",
            "anchors": [{"kind": "page", "value": 1}]
        }
    ]
