# api/tests/test_qa_integration.py
"""
Integration tests for the QA router (vector search + chat).
"""
import pytest
import json
from httpx import AsyncClient
from uuid import uuid4

@pytest.mark.asyncio
async def test_qa_requires_auth(client: AsyncClient):
    """Test that QA endpoint requires authentication."""
    response = await client.post("/qa", json={"query": "What is REQ-001?"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_qa_requires_conversation_id(client: AsyncClient, auth_headers: dict):
    """Test that QA endpoint requires conversation ID."""
    response = await client.post(
        "/qa",
        json={"query": "What is REQ-001?"},
        headers=auth_headers
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_qa_streaming_flow(client: AsyncClient, auth_headers: dict, test_db, mock_user):
    """Test QA streaming flow with conversation."""
    from app.models import Conversation
    from uuid import UUID
    
    conv = Conversation(user_id=UUID(mock_user["user_id"]), title="Test", ready=False)
    test_db.add(conv)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    
    async with client.stream(
        "POST",
        "/qa",
        json={"query": "What is the authentication requirement?", "use_llm": False},
        headers=headers
    ) as response:
        assert response.status_code == 200
        # assert "text/event-stream" in response.headers["content-type"]
        
        events = []
        async for line in response.aiter_lines():
            # Handle potential multiple events in one chunk or missing newlines
            # In testing with ASGITransport, chunks might arrive concatenated
            parts = line.strip().split("\n\n")
            for part in parts:
                if part.startswith("data: "):
                    try:
                        data = json.loads(part[6:])
                        events.append(data)
                    except Exception:
                        pass
        
        # Verify we got citations event
        assert any(e["type"] == "citations" for e in events)
        # Verify we got done event
        assert any(e["type"] == "done" for e in events)


@pytest.mark.asyncio
async def test_qa_stores_chat_history(client: AsyncClient, auth_headers: dict, test_db, mock_user):
    """Test that QA stores messages in chat history."""
    from app.models import Conversation, ChatMessage
    from sqlalchemy import select
    
    conv = Conversation(user_id=mock_user["user_id"], title="Test", ready=False)
    test_db.add(conv)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    
    # helper to consume stream
    async with client.stream(
        "POST",
        "/qa",
        json={"query": "Test query", "use_llm": False},
        headers=headers
    ) as response:
        async for _ in response.aiter_lines():
            pass

    # Check if chat messages were stored
    result = await test_db.execute(
        select(ChatMessage).where(ChatMessage.conversation_id == conv.id)
    )
    messages = result.scalars().all()
    
    # Should have user message and assistant response
    assert len(messages) >= 2


@pytest.mark.asyncio
async def test_qa_with_history(client: AsyncClient, auth_headers: dict, test_db, mock_user):
    """Test QA with conversation history."""
    from app.models import Conversation
    
    conv = Conversation(user_id=mock_user["user_id"], title="Test", ready=False)
    test_db.add(conv)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    
    async with client.stream(
        "POST",
        "/qa",
        json={
            "query": "Follow-up question",
            "use_llm": False,
            "history": [
                {"role": "user", "content": "Previous question"},
                {"role": "assistant", "content": "Previous answer"}
            ]
        },
        headers=headers
    ) as response:
        assert response.status_code == 200

