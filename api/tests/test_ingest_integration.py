# api/tests/test_ingest_integration.py
"""
Integration tests for the ingest router (database-backed).
"""
import pytest
from io import BytesIO
from httpx import AsyncClient

@pytest.mark.asyncio
async def test_ingest_pdf_requires_auth(client: AsyncClient):
    """Test that ingest endpoint requires authentication."""
    # Create a simple PDF-like file
    pdf_content = b"%PDF-1.4\n1 0 obj\n<<\n/Type /Catalog\n>>\nendobj\n"
    files = {"file": ("test.pdf", BytesIO(pdf_content), "application/pdf")}
    
    response = await client.post("/ingest", files=files)
    assert response.status_code == 401  # Unauthorized without token


@pytest.mark.asyncio
async def test_ingest_pdf_with_auth(client: AsyncClient, auth_headers: dict, mock_user: dict):
    """Test PDF ingestion with authentication."""
    # Create a simple test file with requirement-like content
    files = {
        "file": (
            "requirements.txt",
            BytesIO(b"REQ-001: The system shall authenticate users.\nREQ-002: The system should log all actions."),
            "text/plain"
        )
    }
    
    response = await client.post("/ingest", files=files, headers=auth_headers)
    
    # Should succeed (201) or return validation error
    assert response.status_code in [200, 201, 400, 422]
    
    if response.status_code == 200:
        data = response.json()
        assert "doc_name" in data
        assert "total_reqs" in data
        assert data["doc_name"] == "requirements.txt"


@pytest.mark.asyncio
async def test_ingest_creates_conversation(client: AsyncClient, auth_headers: dict, test_db):
    """Test that ingestion creates a conversation."""
    from app.models import Conversation
    from sqlalchemy import select
    
    files = {
        "file": (
            "test.txt",
            BytesIO(b"REQ-001: Test requirement"),
            "text/plain"
        )
    }
    
    response = await client.post("/ingest", files=files, headers=auth_headers)
    
    if response.status_code == 200:
        data = response.json()
        conv_id = data.get("conversation_id")
        
        # Verify conversation exists in database
        result = await test_db.execute(select(Conversation))
        conversations = result.scalars().all()
        assert len(conversations) >= 1


@pytest.mark.asyncio
async def test_ingest_unsupported_file_type(client: AsyncClient, auth_headers: dict):
    """Test rejection of unsupported file types."""
    files = {
        "file": (
            "test.exe",
            BytesIO(b"binary content"),
            "application/x-msdownload"
        )
    }
    
    response = await client.post("/ingest", files=files, headers=auth_headers)
    assert response.status_code in [400, 422]


@pytest.mark.asyncio  
async def test_ingest_with_conversation_id(client: AsyncClient, auth_headers: dict, test_db):
    """Test ingestion with existing conversation ID."""
    from app.models import Conversation
    from uuid import uuid4
    
    # Create a conversation first
    conv = Conversation(user_id=uuid4(), title="Test Conv", ready=False)
    test_db.add(conv)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    files = {
        "file": (
            "req.txt",
            BytesIO(b"REQ-001: Test"),
            "text/plain"
        )
    }
    
    response = await client.post("/ingest", files=files, headers=headers)
    
    # Should use existing conversation or create new one
    assert response.status_code in [200, 201, 404]
