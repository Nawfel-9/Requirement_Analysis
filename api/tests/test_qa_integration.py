# api/tests/test_qa_integration.py
"""
Integration tests for the QA router (vector search + chat).
"""
import json

import numpy as np
import pytest
from httpx import AsyncClient

from sqlalchemy import select, text

from app.models import ChatMessage, Conversation, Requirement
from .conftest import needs_postgres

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


async def ask(client, headers, **body):
    """Ask a question and return the events of the stream."""
    response = await client.post("/qa", json=body, headers=headers)
    assert response.status_code == 200
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


@pytest.fixture
async def headers(test_db, test_conversation, auth_headers):
    """A conversation with three requirements, without embeddings."""
    for req_id, text in [
        ("REQ-001", "The system shall require a password at login."),
        ("REQ-002", "The brakes shall stop the vehicle on wet roads."),
        ("REQ-003", "The display should show the battery level."),
    ]:
        test_db.add(Requirement(conversation_id=test_conversation.id, req_id=req_id, text=text))
    await test_db.commit()
    return {**auth_headers, "x-conversation-id": str(test_conversation.id)}


async def test_qa_without_llm_returns_citations_only(client, headers):
    events = await ask(client, headers, query="password login", use_llm=False)
    assert [e["type"] for e in events] == ["citations", "done"]
    assert [c["req_id"] for c in events[0]["citations"]] == ["REQ-001"]


async def test_qa_streams_the_answer_and_stores_it(client, headers, test_db):
    events = await ask(client, headers, query="password login")
    assert [e["type"] for e in events] == ["citations", "chunk", "chunk", "chunk", "done"]
    answer = "".join(e["token"] for e in events if e["type"] == "chunk")
    messages = (await test_db.execute(select(ChatMessage))).scalars().all()
    assert {m.role: m.content for m in messages} == {"user": "password login", "assistant": answer}


async def test_qa_sends_history_to_the_model(client, headers, fake_llm):
    await ask(client, headers, query="password login", history=[{"role": "user", "content": "Earlier question"}])
    assert "USER: Earlier question\n" in fake_llm.prompts[-1]
    assert "\\n" not in fake_llm.prompts[-1]  # real line breaks, not the two characters


@needs_postgres
async def test_qa_vector_search_ranks_by_meaning(client, headers):
    await client.post("/index", json={"mode": "rebuild"}, headers=headers)
    events = await ask(client, headers, query="how do brakes behave on wet roads", use_llm=False)
    assert events[0]["citations"][0]["req_id"] == "REQ-002"
    assert len(events[0]["citations"]) == 3


@needs_postgres
async def test_qa_search_misses_nothing_in_a_large_document(client, headers, test_db, test_conversation):
    """The approximate index returned about 40 of 200 requirements here."""
    from app.models import Embedding
    rng = np.random.default_rng(0)
    requirements = [Requirement(conversation_id=test_conversation.id, req_id=f"BIG-{i}", text="Text") for i in range(500)]
    test_db.add_all(requirements)
    await test_db.flush()
    test_db.add_all([Embedding(conversation_id=test_conversation.id, requirement_id=r.id, model_name="m",
                               embedding=rng.normal(size=1024).tolist()) for r in requirements])
    await test_db.commit()
    await client.post("/index", json={"mode": "append"}, headers=headers)  # the three requirements of the fixture
    # PostgreSQL chooses the index by itself when other conversations are in the table
    await test_db.execute(text("SET enable_sort = off"))
    events = await ask(client, headers, query="anything", use_llm=False, top_k=200, use_reranking=False)
    assert len(events[0]["citations"]) == 200
