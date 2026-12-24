# api/tests/test_ingest_integration.py
"""
Integration tests for the ingest router: upload, detection, storage, embeddings.
"""
import pytest
from sqlalchemy import func, select

from app.models import Conversation, Embedding, IngestionRun, Requirement

SPEC = b"""Braking system
REQ-001: The system shall stop the vehicle.
This applies in every weather.
REQ-002: The system should log all actions.
"""


def upload(name, content=SPEC):
    return {"file": (name, content, "application/octet-stream")}


async def test_ingest_requires_auth(client):
    response = await client.post("/ingest", files=upload("spec.txt"))
    assert response.status_code == 401


async def test_ingest_stores_requirements(client, auth_headers, test_db):
    response = await client.post("/ingest", files=upload("spec.txt"), headers=auth_headers)
    assert response.status_code == 202

    conversation = (await test_db.execute(select(Conversation))).scalar_one()
    assert str(conversation.id) == response.json()["conversation_id"]
    assert conversation.title == "spec"
    await test_db.refresh(conversation)
    assert conversation.ready is True

    found = {r.req_id: r for r in (await test_db.execute(select(Requirement))).scalars()}
    assert set(found) == {"REQ-001", "REQ-002"}
    assert found["REQ-001"].text.endswith("This applies in every weather.")
    assert [found["REQ-001"].priority, found["REQ-002"].priority] == ["must", "should"]
    assert [a["value"] for a in found["REQ-001"].anchors] == [2, 3]
    assert await test_db.scalar(select(func.count()).select_from(Embedding)) == 2
    assert (await test_db.execute(select(IngestionRun))).scalar_one().status == "success"


async def test_ingest_uses_existing_conversation(client, auth_headers, test_db, test_conversation):
    headers = {**auth_headers, "x-conversation-id": str(test_conversation.id)}
    response = await client.post("/ingest", files=upload("spec.md"), headers=headers)
    assert response.json()["conversation_id"] == str(test_conversation.id)
    assert await test_db.scalar(select(func.count()).select_from(Conversation)) == 1


async def test_ingest_rejects_unsupported_file(client, auth_headers, test_db):
    response = await client.post("/ingest", files=upload("test.exe"), headers=auth_headers)
    assert response.status_code == 400
    assert await test_db.scalar(select(func.count()).select_from(Conversation)) == 0


async def test_ingest_failure_is_recorded(client, auth_headers, test_db):
    """A damaged file must not leave the conversation waiting forever."""
    response = await client.post("/ingest", files=upload("broken.pdf", b"not a pdf"), headers=auth_headers)
    assert response.status_code == 202
    conversation = (await test_db.execute(select(Conversation))).scalar_one()
    await test_db.refresh(conversation)
    assert conversation.ready is True
    run = (await test_db.execute(select(IngestionRun))).scalar_one()
    assert run.status == "failed" and run.error_message


async def test_uploaded_file_name_is_not_used_as_a_path(client, auth_headers, tmp_path):
    response = await client.post("/ingest", files=upload("../../escape.txt"), headers=auth_headers)
    assert response.status_code == 202
    assert [p.name for p in tmp_path.rglob("*")] == ["ingest_temp"]  # and the copy is removed
