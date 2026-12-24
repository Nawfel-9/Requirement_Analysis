"""Test cases: writing them from the requirements, review, coverage and export."""
import csv
import io
import logging
from collections import Counter
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from ..auth import get_current_user
from ..case_writer import write_from_template, write_with_model
from ..database import get_db
from ..dependencies import current_conversation
from ..models import Conversation, Requirement, TestCase

logger = logging.getLogger(__name__)
router = APIRouter(tags=["tests"])

Priority = Literal["must", "should", "may", "unspecified"]
Status = Literal["pending", "approved", "rejected"]


class GenerateRequest(BaseModel):
    max_per_req: int = 1
    use_llm: bool = True


class GenerateResult(BaseModel):
    total_requirements: int
    total_tests: int  # without the tests written by hand
    tests_kept: int  # approved or edited, from an earlier generation
    traceability: dict[str, list[str]]  # requirement -> its tests


class CoverageReport(BaseModel):
    total_requirements: int
    total_tests: int
    total_manual_tests: int
    total_auto_tests: int
    uncovered_req_ids: list[str]
    coverage_percentage: float
    breakdown_by_status: dict[str, int]


class TestCaseCreate(BaseModel):
    req_id: str
    title: str
    steps: list[str]
    expected: str
    priority: Priority = "unspecified"


class TestCaseUpdate(BaseModel):
    title: str | None = None
    steps: list[str] | None = None
    expected: str | None = None
    priority: Priority | None = None


class TestCaseResponse(BaseModel, from_attributes=True):
    id: UUID
    test_id: str  # TEST-001-01
    req_id: str  # REQ-001
    title: str
    priority: Priority
    rtypes: list[str]
    steps: list[str]
    expected: str
    status: Status
    is_manual: bool
    is_edited: bool
    version: int
    created_at: datetime
    updated_at: datetime


def tests_of(conversation: Conversation):
    """The test cases of a conversation, each with its requirement."""
    return (
        select(TestCase)
        .where(TestCase.conversation_id == conversation.id)
        .options(joinedload(TestCase.requirement))
        .order_by(TestCase.created_at, TestCase.test_id)
    )


async def owned_test(
    test_uuid: UUID, conversation: Conversation = Depends(current_conversation), db: AsyncSession = Depends(get_db)
) -> TestCase:
    """The test case in the address, if it is in a conversation of the user."""
    test = await db.scalar(tests_of(conversation).where(TestCase.id == test_uuid))
    if not test:
        raise HTTPException(404, "Test case not found")
    return test


async def save(db: AsyncSession, test: TestCase) -> TestCaseResponse:
    await db.commit()
    await db.refresh(test, ["created_at", "updated_at", "requirement"])
    return TestCaseResponse.model_validate(test)


def free_test_id(req_id: str, used: set[str]) -> str:
    """The first test ID of this requirement that is not used yet. Adds it to `used`."""
    number = 1
    while (test_id := f"TEST-{req_id.replace('REQ-', '')}-{number:02d}") in used:
        number += 1
    used.add(test_id)
    return test_id


def is_kept(test: TestCase) -> bool:
    """Work of a person: written by hand, approved, or changed without being rejected."""
    return test.is_manual or test.status == "approved" or (test.is_edited and test.status != "rejected")


# ----- Writing -----


@router.post("/generate-tests")
async def generate_tests(
    body: GenerateRequest,
    conversation: Conversation = Depends(current_conversation),
    db: AsyncSession = Depends(get_db),
) -> GenerateResult:
    """Writes the missing tests. Replaces those nobody has reviewed, and keeps the others."""
    requirements = (await db.scalars(select(Requirement).where(Requirement.conversation_id == conversation.id))).all()
    used: set[str] = set()
    traceability: dict[str, list[str]] = {}
    for test in await db.scalars(tests_of(conversation)):
        if not is_kept(test):
            await db.delete(test)
            continue
        used.add(test.test_id)
        if not test.is_manual:
            traceability.setdefault(test.req_id, []).append(test.test_id)
    await db.flush()  # frees the IDs of the deleted tests
    kept = sum(map(len, traceability.values()))

    for requirement in requirements:
        done = len(traceability.get(requirement.req_id, []))
        missing = body.max_per_req - done
        if missing <= 0:
            continue
        cases = []
        if body.use_llm:
            try:
                cases = await write_with_model(requirement, missing)
            except Exception as exc:
                logger.warning("Templates are used for %s: %s", requirement.req_id, exc)
        for case in cases or write_from_template(requirement, missing, start=done):
            test_id = free_test_id(requirement.req_id, used)
            db.add(TestCase(
                conversation_id=conversation.id,
                requirement_id=requirement.id,
                test_id=test_id,
                priority=requirement.priority,
                rtypes=requirement.rtypes,
                meta={"llm_generated": bool(cases)},
                **case,
            ))
            traceability.setdefault(requirement.req_id, []).append(test_id)
    await db.commit()
    return GenerateResult(
        total_requirements=len(requirements),
        total_tests=sum(map(len, traceability.values())),
        tests_kept=kept,
        traceability=traceability,
    )


@router.post("/tests")
async def create_manual_test(
    body: TestCaseCreate, conversation: Conversation = Depends(current_conversation), db: AsyncSession = Depends(get_db)
) -> TestCaseResponse:
    requirement = await db.scalar(
        select(Requirement).where(Requirement.conversation_id == conversation.id, Requirement.req_id == body.req_id)
    )
    if not requirement:
        raise HTTPException(404, f"Requirement {body.req_id} not found")
    used = set(await db.scalars(select(TestCase.test_id).where(TestCase.conversation_id == conversation.id)))
    test = TestCase(
        conversation_id=conversation.id,
        requirement_id=requirement.id,
        test_id=free_test_id(body.req_id, used),
        rtypes=requirement.rtypes,
        is_manual=True,
        **body.model_dump(exclude={"req_id"}),
    )
    db.add(test)
    return await save(db, test)


@router.post("/tests/{test_uuid}/regenerate")
async def regenerate_test(test: TestCase = Depends(owned_test), db: AsyncSession = Depends(get_db)) -> TestCaseResponse:
    """A new version from the model. The test does not change if the model fails."""
    try:
        [case] = await write_with_model(test.requirement, 1)
    except Exception as exc:
        raise HTTPException(502, f"The model could not write the test again: {exc}")
    for name, value in case.items():
        setattr(test, name, value)
    test.version += 1
    test.is_edited = False
    test.status = "pending"
    return await save(db, test)


# ----- Review -----


@router.get("/tests")
async def list_tests(
    conversation: Conversation = Depends(current_conversation),
    db: AsyncSession = Depends(get_db),
    status: Status | None = None,
) -> list[TestCaseResponse]:
    query = tests_of(conversation)
    if status:
        query = query.where(TestCase.status == status)
    return [TestCaseResponse.model_validate(test) for test in await db.scalars(query)]


@router.get("/tests/{test_uuid}")
async def get_test(test: TestCase = Depends(owned_test)) -> TestCaseResponse:
    return TestCaseResponse.model_validate(test)


@router.put("/tests/{test_uuid}")
async def update_test(
    body: TestCaseUpdate, test: TestCase = Depends(owned_test), db: AsyncSession = Depends(get_db)
) -> TestCaseResponse:
    """The new text has not been reviewed, so an approved test waits for approval again."""
    for name, value in body.model_dump(exclude_none=True).items():
        setattr(test, name, value)
    test.is_edited = True
    if test.status == "approved":
        test.status = "pending"
    return await save(db, test)


async def review(test: TestCase, status: Status, user: UUID, db: AsyncSession) -> dict:
    test.status = status
    # A new dict: SQLAlchemy does not notice changes made inside the old one
    test.meta = {**(test.meta or {}), f"{status}_by": str(user), f"{status}_at": datetime.now(timezone.utc).isoformat()}
    await db.commit()
    return {"status": status, "test_id": test.test_id}


@router.put("/tests/{test_uuid}/approve")
async def approve_test(
    test: TestCase = Depends(owned_test), user: UUID = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    return await review(test, "approved", user, db)


@router.put("/tests/{test_uuid}/reject")
async def reject_test(
    test: TestCase = Depends(owned_test), user: UUID = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    return await review(test, "rejected", user, db)


@router.delete("/tests/{test_uuid}")
async def delete_test(test: TestCase = Depends(owned_test), db: AsyncSession = Depends(get_db)) -> dict:
    await db.delete(test)
    await db.commit()
    return {"message": "Test case deleted", "test_id": test.test_id}


# ----- Reports -----


@router.get("/generate-tests/coverage")
async def coverage(
    conversation: Conversation = Depends(current_conversation), db: AsyncSession = Depends(get_db)
) -> CoverageReport:
    """Which requirements have no test yet."""
    req_ids = set(await db.scalars(select(Requirement.req_id).where(Requirement.conversation_id == conversation.id)))
    tests = (await db.scalars(tests_of(conversation))).all()
    uncovered = req_ids - {test.req_id for test in tests}
    manual = sum(test.is_manual for test in tests)
    statuses = Counter({"pending": 0, "approved": 0, "rejected": 0})
    statuses.update(test.status for test in tests)
    return CoverageReport(
        total_requirements=len(req_ids),
        total_tests=len(tests),
        total_manual_tests=manual,
        total_auto_tests=len(tests) - manual,
        uncovered_req_ids=sorted(uncovered),
        coverage_percentage=round(100 * (1 - len(uncovered) / len(req_ids)), 2) if req_ids else 0.0,
        breakdown_by_status=statuses,
    )


@router.get("/generate-tests/export/tests.csv")
async def export_csv(
    conversation: Conversation = Depends(current_conversation), db: AsyncSession = Depends(get_db)
) -> Response:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["test_id", "req_id", "status", "title", "priority", "expected", "steps"])
    for test in await db.scalars(tests_of(conversation)):
        writer.writerow([test.test_id, test.req_id, test.status, test.title, test.priority, test.expected,
                         "; ".join(test.steps)])
    return Response(
        output.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=tests.csv"}
    )
