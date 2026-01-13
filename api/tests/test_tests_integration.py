# api/tests/test_tests_integration.py
"""
Integration tests for the test generation router.
"""
import pytest
from httpx import AsyncClient
from uuid import uuid4

@pytest.mark.asyncio
async def test_generate_tests_requires_auth(client: AsyncClient):
    """Test that generate-tests endpoint requires authentication."""
    response = await client.post("/generate-tests", json={"max_per_req": 1})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_generate_tests_requires_conversation_id(client: AsyncClient, auth_headers: dict):
    """Test that generate-tests requires conversation ID."""
    response = await client.post(
        "/generate-tests",
        json={"max_per_req": 1},
        headers=auth_headers
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_generate_tests_with_no_requirements(client: AsyncClient, auth_headers: dict, test_db):
    """Test test generation with no requirements."""
    from app.models import Conversation
    
    conv = Conversation(user_id=uuid4(), title="Test", ready=False)
    test_db.add(conv)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    response = await client.post(
        "/generate-tests",
        json={"max_per_req": 1, "use_llm": False},
        headers=headers
    )
    
    assert response.status_code == 200
    data = response.json()
    assert data["total_requirements"] == 0
    assert data["total_tests"] == 0
    assert data["coverage_req_to_test"] == 0.0


@pytest.mark.asyncio
async def test_generate_tests_creates_test_cases(client: AsyncClient, auth_headers: dict, test_db, sample_requirements):
    """Test that test generation creates test cases in database."""
    from app.models import Conversation, Requirement, TestCase
    from sqlalchemy import select
    
    # Create conversation with requirements
    conv = Conversation(user_id=uuid4(), title="Test", ready=True)
    test_db.add(conv)
    await test_db.flush()
    
    for req_data in sample_requirements[:2]:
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
    response = await client.post(
        "/generate-tests",
        json={"max_per_req": 2, "use_llm": False},
        headers=headers
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["total_requirements"] == 2
    assert data["total_tests"] == 4  # 2 reqs * 2 tests each
    assert data["coverage_req_to_test"] == 200.0
    assert len(data["traceability"]) == 2
    
    # Verify test cases in database
    result = await test_db.execute(
        select(TestCase).where(TestCase.conversation_id == conv.id)
    )
    test_cases = result.scalars().all()
    assert len(test_cases) == 4


@pytest.mark.asyncio
async def test_generate_tests_traceability(client: AsyncClient, auth_headers: dict, test_db, sample_requirements):
    """Test that traceability matrix is correctly generated."""
    from app.models import Conversation, Requirement
    
    conv = Conversation(user_id=uuid4(), title="Test", ready=True)
    test_db.add(conv)
    await test_db.flush()
    
    req = Requirement(
        conversation_id=conv.id,
        req_id="REQ-001",
        text="Test requirement",
        rtype_primary="functional",
        priority="must",
        anchors=[]
    )
    test_db.add(req)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    response = await client.post(
        "/generate-tests",
        json={"max_per_req": 3, "use_llm": False},
        headers=headers
    )
    
    assert response.status_code == 200
    data = response.json()
    
    # Check traceability structure
    assert "REQ-001" in data["traceability"]
    assert len(data["traceability"]["REQ-001"]) == 3  # 3 tests for 1 req


@pytest.mark.asyncio
async def test_export_tests_csv(client: AsyncClient, auth_headers: dict, test_db):
    """Test CSV export of test cases."""
    from app.models import Conversation, Requirement, TestCase
    
    conv = Conversation(user_id=uuid4(), title="Test", ready=True)
    test_db.add(conv)
    await test_db.flush()
    
    req = Requirement(
        conversation_id=conv.id,
        req_id="REQ-001",
        text="Test",
        rtype_primary="functional",
        priority="must",
        anchors=[]
    )
    test_db.add(req)
    await test_db.flush()
    
    test_case = TestCase(
        conversation_id=conv.id,
        requirement_id=req.id,
        test_id="TEST-001-01",
        title="Test case",
        priority="must",
        steps=["Step 1", "Step 2"],
        expected="Expected result"
    )
    test_db.add(test_case)
    await test_db.commit()
    await test_db.refresh(conv)
    
    headers = {**auth_headers, "x-conversation-id": str(conv.id)}
    response = await client.get("/generate-tests/export/tests.csv", headers=headers)
    
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert "TEST-001-01" in response.text
