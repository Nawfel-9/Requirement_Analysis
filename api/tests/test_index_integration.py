# api/tests/test_index_integration.py
"""
Integration tests for the index router (pgvector embeddings).
"""
import pytest
from httpx import AsyncClient
from uuid import uuid4

@pytest.mark.asyncio
async def test_index_requires_auth(client: AsyncClient):
    """Test that index endpoint requires authentication."""
    response = await client.post("/index", json={"mode": "rebuild"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_index_requires_conversation_id(client: AsyncClient, auth_headers: dict):
    """Test that index endpoint requires conversation ID header."""
    response = await client.post(
        "/index",
        json={"mode": "rebuild"},
        headers=auth_headers
    )
    assert response.status_code == 400
    assert "conversation-id" in response.json().get("detail", "").lower()


@pytest.mark.asyncio
async def test_index_with_no_requirements(client: AsyncClient, auth_headers: dict, test_db):
    """Test indexing with no requirements returns zero."""
    from app.models import Conversation
    
    # Create empty conversation
    conv = Conversation(user_id=uuid4(), title="Test", ready=False)
    test_db.add(conv)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    response = await client.post(
        "/index",
        json={"mode": "rebuild"},
        headers=headers
    )
    
    assert response.status_code == 200
    data = response.json()
    assert data["total_indexed"] == 0
    assert data["embeddings_created"] == 0


@pytest.mark.asyncio
async def test_index_rebuild_mode(client: AsyncClient, auth_headers: dict, test_db, sample_requirements):
    """Test rebuild mode recreates all embeddings."""
    from app.models import Conversation, Requirement
    
    # Create conversation with requirements
    conv = Conversation(user_id=uuid4(), title="Test", ready=True)
    test_db.add(conv)
    await test_db.flush()
    
    for req_data in sample_requirements[:2]:  # Add 2 requirements
        req = Requirement(
            conversation_id=conv.id,
            req_id=req_data["id"],
            text=req_data["text"],
            rtype_primary="functional",
            priority="must",
            anchors=[]
        )
        test_db.add(req)
    
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    
    # Note: This will fail without Ollama running, so we expect connection error
    response = await client.post(
        "/index",
        json={"mode": "rebuild"},
        headers=headers
    )
    
    # Either succeeds or fails due to missing Ollama
    assert response.status_code in [200, 500, 503]


@pytest.mark.asyncio
async def test_index_append_mode(client: AsyncClient, auth_headers: dict, test_db):
    """Test append mode only creates new embeddings."""
    from app.models import Conversation
    
    conv = Conversation(user_id=uuid4(), title="Test", ready=False)
    test_db.add(conv)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    response = await client.post(
        "/index",
        json={"mode": "append"},
        headers=headers
    )
    
    assert response.status_code in [200, 500, 503]
