# api/tests/conftest.py
"""
Pytest configuration and fixtures for Requirements Engineering platform tests.
"""
import pytest
import pytest_asyncio
import contextlib
import json
from typing import AsyncGenerator
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from httpx import AsyncClient, ASGITransport
from uuid import uuid4

from app.database import Base, get_db
from app.main import app
from app.models import Conversation


# Test database URL (in-memory SQLite for fast tests)
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture
async def test_engine():
    """Create test database engine with in-memory SQLite."""
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        future=True,
    )
    
    # Create all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    yield engine
    
    # Drop all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    
    await engine.dispose()


@pytest_asyncio.fixture
async def test_db(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create test database session."""
    AsyncTestingSessionLocal = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    
    async with AsyncTestingSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def client(test_db, mock_user):
    """
    Create test client with database override.
    """
    from app.auth import get_current_user
    
    # Override database dependency
    async def override_get_db():
        yield test_db
    
    app.dependency_overrides[get_db] = override_get_db
    
    # Override auth dependency
    async def override_get_current_user():
        return mock_user
        
    app.dependency_overrides[get_current_user] = override_get_current_user
    
    # Create test client
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    
    # Clean up
    app.dependency_overrides.clear()


@pytest.fixture
def mock_user():
    """Mock authenticated user data."""
    return {
        "user_id": str(uuid4()),
        "email": "test@example.com",
        "role": "authenticated"
    }


@pytest.fixture
def auth_headers(mock_user):
    """
    Generate mock authorization headers.
    In real tests, you would generate a valid JWT.
    For now, we'll mock the get_current_user dependency.
    """
    # Note: In production tests, generate real JWTs or mock the auth dependency
    return {
        "Authorization": f"Bearer mock-token-{mock_user['user_id']}"
    }


@pytest_asyncio.fixture
async def test_conversation(test_db, mock_user):
    """Create a test conversation."""
    conversation = Conversation(
        user_id=mock_user["user_id"],
        title="Test Conversation",
        ready=True
    )
    test_db.add(conversation)
    await test_db.commit()
    await test_db.refresh(conversation)
    return conversation


@pytest.fixture(autouse=True)
def mock_llm_calls(monkeypatch):
    """
    Auto-mock all LLM API calls to avoid dependency on Ollama during tests.
    """
    import httpx
    from unittest.mock import AsyncMock
    
    async def mock_post(*args, **kwargs):
        """Mock httpx.AsyncClient.post for LLM calls."""
        url = str(args[0]) if args else kwargs.get("url", "")
        
        # Mock Ollama embeddings
        if "embeddings" in url:
            return AsyncMock(
                status_code=200,
                json=lambda: {"embedding": [0.1] * 768}
            )
        
        # Mock Ollama generation
        if "generate" in url:
            return AsyncMock(
                status_code=200,
                json=lambda: {"response": "Mocked LLM response"}
            )
        
        # Default mock
        return AsyncMock(status_code=200, json=lambda: {})
    
        return AsyncMock(status_code=200, json=lambda: {})
    
    monkeypatch.setattr("httpx.AsyncClient.post", mock_post)

    original_stream = httpx.AsyncClient.stream

    # Mock stream for Ollama
    @contextlib.asynccontextmanager
    async def mock_stream(self, method, url, *args, **kwargs):
        # Only mock Ollama calls
        if "ollama" in str(url) or "api/generate" in str(url):
            class MockResponse:
                def __init__(self):
                    self.status_code = 200
                    self.headers = {"content-type": "text/event-stream"}
                
                async def aiter_lines(self):
                    # Yield chunks simulating Ollama
                    yield json.dumps({"response": "Mocked ", "done": False})
                    yield json.dumps({"response": "Streaming ", "done": False})
                    yield json.dumps({"response": "Response", "done": True})
            
            yield MockResponse()
        else:
            # Delegate to original stream for app requests
            async with original_stream(self, method, url, *args, **kwargs) as resp:
                yield resp

    monkeypatch.setattr("httpx.AsyncClient.stream", mock_stream)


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
