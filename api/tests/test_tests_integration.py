# api/tests/test_tests_integration.py
"""
Integration tests for the test generation router.
"""
from datetime import datetime

import pytest
from httpx import AsyncClient
from uuid import UUID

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
async def test_generate_tests_with_no_requirements(client: AsyncClient, auth_headers: dict, mock_user, test_db):
    """Test test generation with no requirements."""
    from app.models import Conversation
    
    conv = Conversation(user_id=UUID(mock_user["user_id"]), title="Test", ready=False)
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
    assert data["traceability"] == {}


@pytest.mark.asyncio
async def test_generate_tests_creates_test_cases(client: AsyncClient, auth_headers: dict, mock_user, test_db, sample_requirements):
    """Test that test generation creates test cases in database."""
    from app.models import Conversation, Requirement, TestCase
    from sqlalchemy import select
    
    # Create conversation with requirements
    conv = Conversation(user_id=UUID(mock_user["user_id"]), title="Test", ready=True)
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
    assert all(len(ids) == 2 for ids in data["traceability"].values())
    assert len(data["traceability"]) == 2
    
    # Verify test cases in database
    result = await test_db.execute(
        select(TestCase).where(TestCase.conversation_id == conv.id)
    )
    test_cases = result.scalars().all()
    assert len(test_cases) == 4


@pytest.mark.asyncio
async def test_generate_tests_traceability(client: AsyncClient, auth_headers: dict, mock_user, test_db, sample_requirements):
    """Test that traceability matrix is correctly generated."""
    from app.models import Conversation, Requirement
    
    conv = Conversation(user_id=UUID(mock_user["user_id"]), title="Test", ready=True)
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
async def test_export_tests_csv(client: AsyncClient, auth_headers: dict, mock_user, test_db):
    """Test CSV export of test cases."""
    from app.models import Conversation, Requirement, TestCase
    
    conv = Conversation(user_id=UUID(mock_user["user_id"]), title="Test", ready=True)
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


async def test_generate_tests_with_llm(client, auth_headers, test_db, test_conversation):
    from app.models import Requirement
    test_db.add(Requirement(conversation_id=test_conversation.id, req_id="REQ-001", text="Test requirement"))
    await test_db.commit()
    headers = {**auth_headers, "x-conversation-id": str(test_conversation.id)}
    response = await client.post("/generate-tests", json={"max_per_req": 1, "use_llm": True}, headers=headers)
    assert response.json()["total_tests"] == 1
    listed = (await client.get("/tests", headers=headers)).json()
    assert [t["title"] for t in listed] == ["Check it"]


async def test_other_user_cannot_read_or_change_tests(client, auth_headers, other_headers, test_db, test_conversation):
    from app.models import Requirement, TestCase
    req = Requirement(conversation_id=test_conversation.id, req_id="REQ-001", text="Secret")
    test_db.add(req)
    await test_db.flush()
    case = TestCase(
        conversation_id=test_conversation.id, requirement_id=req.id, test_id="TEST-001-01",
        title="Secret test", steps=["Step"], expected="Result",
    )
    test_db.add(case)
    await test_db.commit()

    headers = {**other_headers, "x-conversation-id": str(test_conversation.id)}
    for path in ("/generate-tests/export/tests.csv", "/generate-tests/coverage", "/tests", "/qa/requirements"):
        response = await client.get(path, headers=headers)
        assert response.status_code == 404, path
        assert "Secret" not in response.text
    assert (await client.get(f"/conversations/{test_conversation.id}", headers=other_headers)).status_code == 404
    case_path = f"/tests/{case.id}"
    for method, path in [("GET", case_path), ("PUT", case_path), ("DELETE", case_path), ("PUT", case_path + "/approve"),
                         ("PUT", case_path + "/reject"), ("POST", case_path + "/regenerate")]:
        response = await client.request(method, path, headers=headers, json={"title": "Changed"} if method == "PUT" else None)
        assert response.status_code == 404, (method, path)

    # The owner still can
    own = {**auth_headers, "x-conversation-id": str(test_conversation.id)}
    assert (await client.get(case_path, headers=own)).json()["title"] == "Secret test"
    assert (await client.put(case_path + "/approve", headers=own)).status_code == 200
    await test_db.refresh(case)
    assert case.meta["approved_by"] == str(test_conversation.user_id)
    assert datetime.fromisoformat(case.meta["approved_at"]).year >= 2026
    assert (await client.delete(case_path, headers=own)).status_code == 200


@pytest.fixture
async def one_requirement(auth_headers, test_db, test_conversation):
    """Headers of a conversation with a single requirement, REQ-001."""
    from app.models import Requirement
    test_db.add(Requirement(conversation_id=test_conversation.id, req_id="REQ-001", text="The system shall stop."))
    await test_db.commit()
    return {**auth_headers, "x-conversation-id": str(test_conversation.id)}


async def listed_tests(client, headers):
    return {t["test_id"]: t for t in (await client.get("/tests", headers=headers)).json()}


async def test_generating_again_keeps_the_work_of_people(client, one_requirement):
    headers, body = one_requirement, {"max_per_req": 4, "use_llm": False}
    await client.post("/generate-tests", json=body, headers=headers)
    before = await listed_tests(client, headers)
    approved, edited, rejected, pending = (before[f"TEST-001-0{i}"]["id"] for i in (1, 2, 3, 4))
    await client.put(f"/tests/{approved}/approve", headers=headers)
    await client.put(f"/tests/{edited}", json={"title": "My version"}, headers=headers)
    await client.put(f"/tests/{rejected}", json={"title": "Bad version"}, headers=headers)
    await client.put(f"/tests/{rejected}/reject", headers=headers)
    manual = (await client.post("/tests", headers=headers, json={
        "req_id": "REQ-001", "title": "By hand", "steps": ["Look"], "expected": "Fine"})).json()

    for _ in range(2):  # Again and again
        result = (await client.post("/generate-tests", json=body, headers=headers)).json()
        assert (result["total_tests"], result["tests_kept"]) == (4, 2)
        assert len(result["traceability"]["REQ-001"]) == 4

    after = {t["id"]: t for t in (await listed_tests(client, headers)).values()}
    assert len(after) == 5
    assert after[approved]["status"] == "approved"
    assert after[edited]["title"] == "My version"
    assert after[manual["id"]]["title"] == "By hand"
    assert rejected not in after and pending not in after


async def test_no_request_to_the_model_when_everything_is_approved(client, one_requirement, fake_llm):
    headers, body = one_requirement, {"max_per_req": 1, "use_llm": True}
    await client.post("/generate-tests", json=body, headers=headers)
    case = (await listed_tests(client, headers))["TEST-001-01"]
    await client.put(f"/tests/{case['id']}/approve", headers=headers)
    requests = len(fake_llm.prompts)
    result = (await client.post("/generate-tests", json=body, headers=headers)).json()
    assert result["total_tests"] == 1 and len(fake_llm.prompts) == requests


async def test_numbers_of_tests_never_collide(client, one_requirement):
    headers = one_requirement
    new = {"req_id": "REQ-001", "title": "By hand", "steps": ["Look"], "expected": "Fine"}
    first = (await client.post("/tests", json=new, headers=headers)).json()
    second = (await client.post("/tests", json=new, headers=headers)).json()
    # Generating after a test written by hand
    response = await client.post("/generate-tests", json={"max_per_req": 1, "use_llm": False}, headers=headers)
    assert response.status_code == 200
    # Writing one by hand after a deletion
    await client.delete(f"/tests/{first['id']}", headers=headers)
    assert (await client.post("/tests", json=new, headers=headers)).status_code == 200
    assert second["test_id"] == "TEST-001-02"
    assert set(await listed_tests(client, headers)) == {"TEST-001-01", "TEST-001-02", "TEST-001-03"}


async def test_regenerating_never_loses_the_test(client, one_requirement, fake_llm, monkeypatch):
    headers = one_requirement
    await client.post("/generate-tests", json={}, headers=headers)
    [case] = (await client.get("/tests", headers=headers)).json()
    path = f"/tests/{case['id']}"
    await client.put(path, json={"title": "My version"}, headers=headers)

    async def offline(prompt):
        raise RuntimeError("no network")

    working = fake_llm.generate
    monkeypatch.setattr("app.llm_client.generate", offline)
    assert (await client.post(path + "/regenerate", headers=headers)).status_code == 502
    assert (await client.get(path, headers=headers)).json()["title"] == "My version"
    monkeypatch.setattr("app.llm_client.generate", working)
    new = (await client.post(path + "/regenerate", headers=headers)).json()
    assert (new["title"], new["version"], new["is_edited"]) == ("Check it", 2, False)


async def test_editing_an_approved_test_asks_for_a_new_review(client, one_requirement):
    headers = one_requirement
    await client.post("/generate-tests", json={}, headers=headers)
    [case] = (await client.get("/tests", headers=headers)).json()
    await client.put(f"/tests/{case['id']}/approve", headers=headers)
    edited = (await client.put(f"/tests/{case['id']}", json={"expected": "Other"}, headers=headers)).json()
    assert (edited["status"], edited["expected"], edited["req_id"]) == ("pending", "Other", "REQ-001")


async def test_templates_replace_the_model_when_it_is_offline(client, one_requirement, monkeypatch):
    async def offline(prompt):
        raise RuntimeError("no network")

    monkeypatch.setattr("app.llm_client.generate", offline)
    await client.post("/generate-tests", json={"max_per_req": 3}, headers=one_requirement)
    titles = [test["title"] for test in (await client.get("/tests", headers=one_requirement)).json()]
    assert titles == ["Test REQ-001: Normal Operation", "Test REQ-001: Boundary Condition", "Test REQ-001: Error Handling"]
    report = (await client.get("/generate-tests/coverage", headers=one_requirement)).json()
    assert (report["coverage_percentage"], report["breakdown_by_status"]["pending"]) == (100.0, 3)
