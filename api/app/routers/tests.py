# api/app/routers/tests_db.py
"""
Database-backed test generation router with interactive editing support.
"""
from fastapi import APIRouter, Depends, HTTPException, Header
from fastapi.responses import Response
from pydantic import BaseModel
from typing import List, Dict, Optional, Literal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timezone
import io, csv

from ..database import get_db
from ..auth import get_current_user
from ..models import Conversation, Requirement, TestCase as DBTestCase
from uuid import UUID

router = APIRouter(prefix="/tests", tags=["tests"])

# Keep backward compatibility with old /generate-tests endpoint
generate_router = APIRouter(prefix="/generate-tests", tags=["tests"])

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _owned_by(user: dict):
    """Condition: the test case is in a conversation of this user."""
    return DBTestCase.conversation_id.in_(
        select(Conversation.id).where(Conversation.user_id == UUID(user["user_id"]))
    )


class GenerateRequest(BaseModel):
    max_per_req: int = 1
    use_llm: bool = True  # Default to LLM generation for quality test steps

class TestCaseResponse(BaseModel):
    id: str  # UUID
    test_id: str  # TEST-001-01
    req_id: str  # REQ-001
    title: str
    priority: Literal["must","should","may","unspecified"] = "unspecified"
    rtypes: List[str] = []
    steps: List[str]
    expected: str
    status: Literal["pending", "approved", "rejected"] = "pending"
    is_manual: bool = False
    is_edited: bool = False
    version: int = 1
    created_at: str
    updated_at: str

class TestCaseUpdate(BaseModel):
    title: Optional[str] = None
    steps: Optional[List[str]] = None
    expected: Optional[str] = None
    priority: Optional[Literal["must","should","may","unspecified"]] = None

class TestCaseCreate(BaseModel):
    req_id: str  # Link to requirement
    title: str
    steps: List[str]
    expected: str
    priority: Literal["must","should","may","unspecified"] = "unspecified"

class GenerateResult(BaseModel):
    total_requirements: int
    total_tests: int
    tests_kept: int = 0  # approved or edited, from an earlier generation
    coverage_req_to_test: float
    traceability: Dict[str, List[str]]

class CoverageReport(BaseModel):
    """Coverage reporting for test case generation."""
    total_requirements: int
    total_tests: int
    total_manual_tests: int
    total_auto_tests: int
    uncovered_req_ids: List[str]
    coverage_percentage: float
    breakdown_by_status: Dict[str, int]  # {pending: N, approved: M, rejected: K}


def _test_id_for(req_id: str, idx: int = 1) -> str:
    return f"TEST-{req_id.replace('REQ-','')}-{idx:02d}"


def _free_test_id(req_id: str, used: set) -> str:
    """The first test ID of this requirement that is not used yet. Adds it to `used`."""
    idx = 1
    while _test_id_for(req_id, idx) in used:
        idx += 1
    test_id = _test_id_for(req_id, idx)
    used.add(test_id)
    return test_id


def _is_reviewed(test: DBTestCase) -> bool:
    """A person approved this test, or changed it without rejecting it."""
    return test.status == "approved" or (test.is_edited and test.status != "rejected")


def _get_domain_guidance(rtype: str) -> str:
    """
    Return domain-specific test guidance based on requirement type.
    
    This function provides testing guidance that works across domains:
    - Automotive (ISO 26262, ISO/SAE 21434)
    - Software (general web/mobile/backend)
    - Other domains automatically
    
    The LLM will adapt test generation based on the guidance + requirement context.
    """
    rtype_lower = rtype.lower() if rtype else ""
    
    # ============ SAFETY & RELIABILITY ============
    if "safety" in rtype_lower or "functional_safety" in rtype_lower:
        return """DOMAIN: Safety-Critical Systems
- Consider safety integrity levels (ASIL, SIL, DAL)
- Include fault injection and failure mode testing
- Verify fault detection time and safe state transitions
- Test diagnostic coverage and redundancy mechanisms
- Include hazard mitigation verification"""
    
    # ============ SECURITY ============
    elif "security" in rtype_lower or "cybersecurity" in rtype_lower:
        return """DOMAIN: Security & Cybersecurity
- Test authentication and authorization mechanisms
- Verify encryption (in-transit and at-rest)
- Include penetration testing scenarios
- Test input validation and sanitization (SQL injection, XSS)
- Verify secure defaults and least privilege"""
    
    # ============ PERFORMANCE & TIMING ============
    elif "timing" in rtype_lower or "performance" in rtype_lower or "realtime" in rtype_lower:
        return """DOMAIN: Performance & Real-Time
- Measure actual latency/throughput with precise instrumentation
- Test under various load conditions (idle, typical, peak, stress)
- Verify response time requirements and jitter
- Include scalability testing (concurrent users/requests)
- Record percentile measurements (P50, P95, P99)"""
    
    # ============ USABILITY & UX ============
    elif "usability" in rtype_lower or "interface" in rtype_lower or "hmi" in rtype_lower:
        return """DOMAIN: Usability & User Interface
- Test user workflows end-to-end
- Verify responsive design (mobile/tablet/desktop)
- Test accessibility (WCAG, keyboard navigation, screen readers)
- Include error message clarity and guidance
- Verify visual consistency and readability"""
    
    # ============ RELIABILITY & AVAILABILITY ============
    elif "reliability" in rtype_lower or "availability" in rtype_lower:
        return """DOMAIN: Reliability & Availability
- Test error handling and recovery mechanisms
- Verify failover and redundancy
- Include stress testing and endurance testing
- Test graceful degradation under failures
- Verify data consistency and backup/restore"""
    
    # ============ COMPATIBILITY & INTEGRATION ============
    elif "compatibility" in rtype_lower or "integration" in rtype_lower:
        return """DOMAIN: Compatibility & Integration
- Test with different versions/platforms
- Verify API contract compliance
- Include backward/forward compatibility testing
- Test data format conversions
- Verify protocol compliance and interoperability"""
    
    # ============ COMPLIANCE & REGULATORY ============
    elif "compliance" in rtype_lower or "regulatory" in rtype_lower:
        return """DOMAIN: Regulatory Compliance
- Reference specific regulation/standard clauses
- Measure against regulatory limits/thresholds
- Test across required operating conditions
- Document evidence for audits/certification
- Verify traceability to requirements"""
    
    # ============ MAINTAINABILITY ============
    elif "maintainability" in rtype_lower or "diagnostic" in rtype_lower:
        return """DOMAIN: Maintainability & Diagnostics
- Test logging and monitoring capabilities
- Verify error reporting and diagnostic data
- Include testability (unit test, integration test hooks)
- Test configuration management
- Verify documentation accuracy"""
    
    # ============ FUNCTIONAL (DEFAULT) ============
    else:
        return """DOMAIN: Functional Testing
- Verify the specific functionality described
- Test normal/happy path operation
- Include boundary value analysis and edge cases
- Test error handling and invalid inputs
- Verify state transitions and data flow"""


def _template_steps_for_requirement(req_text: str, rtype: str, variation: int = 0) -> tuple:
    """Generate template test steps based on requirement type.
    
    Args:
        req_text: Full requirement text
        rtype: Requirement type (e.g., 'interface_hmi', 'cybersecurity')
        variation: Test variation index (0, 1, 2...) to generate different test approaches
    
    Returns:
        Tuple of (steps: List[str], expected: str)
    """
    # Variation strategies: 0=happy path, 1=boundary/edge case, 2=negative/error case
    variation_suffixes = [
        "(normal operation)",
        "(boundary condition)", 
        "(error handling)"
    ]
    suffix = variation_suffixes[variation % len(variation_suffixes)]
    
    if "interface_hmi" in rtype.lower():
        if variation == 0:
            steps = [
                "Launch the application in normal mode.",
                "Authenticate with a valid user account.",
                f"Verify that the UI displays all required elements as described: {req_text}",
                "Confirm visual layout matches specification."
            ]
            expected = "HMI displays all required elements correctly as specified in the requirement."
        elif variation == 1:
            steps = [
                "Launch the application in low-resolution display mode.",
                "Authenticate with a valid user account.",
                f"Verify that UI elements adapt correctly for the requirement: {req_text}",
                "Check that all controls remain accessible."
            ]
            expected = "HMI adapts to different display conditions while maintaining requirement compliance."
        else:
            steps = [
                "Launch the application.",
                "Attempt to access HMI without authentication.",
                f"Verify proper error handling for: {req_text}",
                "Confirm unauthorized access is prevented."
            ]
            expected = "HMI properly restricts access and shows appropriate error messages."
    
    elif "cybersecurity" in rtype.lower():
        if variation == 0:
            steps = [
                "Prepare valid test certificates and cryptographic keys.",
                f"Perform the secure operation described in: {req_text}",
                "Verify successful authentication and encryption.",
                "Confirm no plaintext data is transmitted."
            ]
            expected = "Operation completes successfully using secure mechanisms as specified."
        elif variation == 1:
            steps = [
                "Prepare expired or weak test certificates.",
                f"Attempt the operation described in: {req_text}",
                "Verify that weak credentials are rejected.",
                "Confirm appropriate security warnings are logged."
            ]
            expected = "System rejects weak security credentials and logs security events."
        else:
            steps = [
                "Prepare test environment without proper certificates.",
                f"Attempt the operation described in: {req_text}",
                "Verify that the operation fails securely.",
                "Confirm no fallback to insecure mode occurs."
            ]
            expected = "System fails securely when security requirements cannot be met."
    
    elif "timing" in rtype.lower() or "performance" in rtype.lower():
        if variation == 0:
            steps = [
                "Prepare system in idle state with no background load.",
                f"Execute the operation described in: {req_text}",
                "Measure execution time using high-precision timer.",
                "Verify timing meets the specified threshold."
            ]
            expected = "Operation completes within the specified time constraint under normal conditions."
        elif variation == 1:
            steps = [
                "Prepare system under moderate background load (50% CPU).",
                f"Execute the operation described in: {req_text}",
                "Measure execution time under load conditions.",
                "Verify timing requirement is still met."
            ]
            expected = "Operation meets timing requirements even under moderate system load."
        else:
            steps = [
                "Prepare system under maximum specified load.",
                f"Execute the operation described in: {req_text}",
                "Measure execution time at system capacity.",
                "Verify behavior at performance boundary."
            ]
            expected = "Operation behavior at maximum load is understood and acceptable."
    
    else:
        # Default functional test template
        if variation == 0:
            steps = [
                "Prepare system in a clean, known initial state.",
                f"Execute the requirement: {req_text}",
                "Observe and record all system outputs, logs, and state changes.",
                "Verify behavior matches expected outcome."
            ]
            expected = "System behavior fully matches the requirement specification with no unexpected side effects."
        elif variation == 1:
            steps = [
                "Prepare system with edge-case input conditions.",
                f"Execute the requirement with boundary values: {req_text}",
                "Observe system behavior at operational limits.",
                "Verify graceful handling of edge cases."
            ]
            expected = "System handles edge cases and boundary conditions appropriately."
        else:
            steps = [
                "Prepare system in error-prone state (low resources, invalid config).",
                f"Attempt to execute: {req_text}",
                "Observe error handling and recovery mechanisms.",
                "Verify system fails safely and logs errors."
            ]
            expected = "System demonstrates robust error handling and fails safely when requirements cannot be met."
    
    return steps, expected


async def _llm_generate_test_cases(
    req_text: str, 
    req_id: str, 
    rtype: str, 
    priority: str,
    max_tests: int = 1
) -> List[dict]:
    """
    Generate test cases using LLM analysis.
    Returns list of test case dicts with steps and expected outcomes.
    """
    import json
    import re
    
    # Build domain-specific guidance based on requirement type
    domain_guidance = _get_domain_guidance(rtype)
    
    prompt = f"""You are an expert automotive software test engineer. Generate {max_tests} detailed, actionable test case(s) for the following requirement.

REQUIREMENT:
- ID: {req_id}
- Type: {rtype}
- Priority: {priority}
- Text: {req_text}

{domain_guidance}

GENERATE TEST CASE(S) WITH:
1. **Title**: Specific test name describing exactly what is being verified (not generic)
2. **Steps**: 5-8 specific, actionable test steps that a tester can execute. Each step must be concrete and measurable. Do NOT use generic steps like "verify behavior matches expected outcome".
3. **Expected**: Specific, measurable pass/fail criteria with concrete values where applicable
4. **Test Data**: Specific input values, configurations, or test fixtures needed

IMPORTANT RULES:
- Steps must be specific to THIS requirement, not generic templates
- Include actual values, thresholds, or conditions from the requirement text
- Each step should be independently verifiable
- Expected result must define clear pass/fail criteria

Return ONLY a valid JSON array:
[
  {{
    "title": "Verify [specific behavior from requirement]",
    "steps": [
      "1. [Specific setup action with concrete details]",
      "2. [Specific action to trigger the requirement]",
      "3. [Specific measurement or observation]",
      "4. [Specific verification with expected values]",
      "5. [Cleanup or reset if needed]"
    ],
    "expected": "[Specific measurable outcome with pass/fail criteria]",
    "test_data": "[Specific test inputs, values, or configurations]"
  }}
]

Generate {max_tests} high-quality test case(s):"""

    try:
        from app.llm_client import get_llm_client
        llm = get_llm_client()
        
        result = await llm.generate(prompt, stream=False)
        response_text = result.get("response", "")
        
        # Parse JSON from response
        match = re.search(r'\[.*\]', response_text, re.DOTALL)
        if match:
            test_cases = json.loads(match.group(0))
            if isinstance(test_cases, list) and test_cases:
                result = []
                for tc in test_cases[:max_tests]:
                    title = tc.get("title", f"Test for {req_id}")
                    steps = tc.get("steps", [])
                    expected = tc.get("expected", "Requirement is satisfied")
                    test_data = tc.get("test_data", "")
                    
                    # Ensure steps is a list
                    if isinstance(steps, str):
                        steps = [s.strip() for s in steps.split("\n") if s.strip()]
                    
                    if steps and expected:
                        result.append({
                            "title": title,
                            "steps": steps,
                            "expected": expected,
                            "test_data": test_data,
                            "llm_generated": True
                        })
                
                if result:
                    print(f"✅ LLM generated {len(result)} test(s) for {req_id}")
                    return result
    except Exception as e:
        print(f"⚠️  LLM test generation failed for {req_id}: {e}")
    
    # Fallback to template - generate variations to match max_tests
    print(f"📋 Using template fallback for {req_id}, generating {max_tests} variation(s)")
    fallback_tests = []
    for variation_idx in range(max_tests):
        steps, expected = _template_steps_for_requirement(req_text, rtype, variation=variation_idx)
        variation_labels = ["Normal Operation", "Boundary Condition", "Error Handling"]
        variation_label = variation_labels[variation_idx % len(variation_labels)]
        
        fallback_tests.append({
            "title": f"Test {req_id}: {variation_label}",
            "steps": steps,
            "expected": expected,
            "test_data": "",
            "llm_generated": False
        })
    return fallback_tests


@generate_router.post("", response_model=GenerateResult)
async def generate_tests(
    body: GenerateRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """
    Generate test cases from requirements and store in database.
    """
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    user_id = UUID(user["user_id"])
    conv_id = UUID(x_conversation_id)
    
    # Verify conversation access
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id,
            Conversation.user_id == user_id
        )
    )
    conversation = result.scalar_one_or_none()
    if not conversation:
        # Create the conversation if it doesn't exist
        conversation = Conversation(id=conv_id, user_id=user_id, title="New Conversation", ready=False)
        db.add(conversation)
        await db.flush()
        await db.refresh(conversation)
    
    # Load requirements
    result = await db.execute(
        select(Requirement).where(Requirement.conversation_id == conv_id)
    )
    requirements = result.scalars().all()
    
    if not requirements:
        return GenerateResult(
            total_requirements=0,
            total_tests=0,
            coverage_req_to_test=0.0,
            traceability={}
        )
    
    # Replace the generated tests that nobody has reviewed. Keep the work of people:
    # tests written by hand, approved or edited.
    result = await db.execute(
        select(DBTestCase)
        .where(DBTestCase.conversation_id == conv_id)
        .order_by(DBTestCase.test_id)
    )
    used_ids = set()
    reviewed = {}  # requirement -> generated tests that are kept
    for test in result.scalars().all():
        if test.is_manual or _is_reviewed(test):
            used_ids.add(test.test_id)
            if not test.is_manual:
                reviewed.setdefault(test.requirement_id, []).append(test.test_id)
        else:
            await db.delete(test)
    
    await db.flush()  # Commit deletions before inserting new tests
    
    # Generate test cases
    traceability = {}
    tests_created = 0
    
    print(f"🧪 Generating tests for {len(requirements)} requirements (use_llm={body.use_llm})...")
    
    for req in requirements:
        kept = reviewed.get(req.id, [])
        if kept:
            traceability[req.req_id] = list(kept)
        missing = body.max_per_req - len(kept)
        if missing <= 0:
            continue
        
        # Use LLM or template generation
        if body.use_llm:
            test_cases = await _llm_generate_test_cases(
                req_text=req.text,
                req_id=req.req_id,
                rtype=req.rtype_primary,
                priority=req.priority,
                max_tests=missing
            )
        else:
            # Template-based generation - create unique variations for each test
            test_cases = []
            for variation_idx in range(len(kept), body.max_per_req):
                steps, expected = _template_steps_for_requirement(
                    req.text, 
                    req.rtype_primary,
                    variation=variation_idx
                )
                
                # Generate unique title based on variation
                variation_labels = [
                    "Normal Operation",
                    "Boundary Condition",
                    "Error Handling"
                ]
                variation_label = variation_labels[variation_idx % len(variation_labels)]
                
                test_cases.append({
                    "title": f"Test {req.req_id}: {variation_label}",
                    "steps": steps,
                    "expected": expected,
                    "test_data": "",
                    "llm_generated": False
                })
        
        # Store generated test cases
        for tc in test_cases[:missing]:
            test_id = _free_test_id(req.req_id, used_ids)
            
            # Store in database
            test_case = DBTestCase(
                conversation_id=conv_id,
                requirement_id=req.id,
                test_id=test_id,
                title=tc["title"],
                priority=req.priority,
                rtypes=req.rtypes,
                steps=tc["steps"],
                expected=tc["expected"],
                meta={"llm_generated": tc.get("llm_generated", False)}
            )
            db.add(test_case)
            tests_created += 1
            
            # Track traceability
            if req.req_id not in traceability:
                traceability[req.req_id] = []
            traceability[req.req_id].append(test_id)
    
    await db.commit()
    
    tests_kept = sum(len(ids) for ids in reviewed.values())
    total_tests = tests_created + tests_kept
    coverage = round((total_tests / len(requirements)) * 100.0, 2)
    
    return GenerateResult(
        total_requirements=len(requirements),
        total_tests=total_tests,
        tests_kept=tests_kept,
        coverage_req_to_test=coverage,
        traceability=traceability
    )

@generate_router.get("/export/tests.csv")
async def export_tests_csv(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Export test cases as CSV."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    
    # Verify conversation access
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id,
            Conversation.user_id == UUID(user["user_id"])
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Load test cases with their linked requirements to get the actual req_id
    result = await db.execute(
        select(DBTestCase, Requirement.req_id)
        .join(Requirement, DBTestCase.requirement_id == Requirement.id)
        .where(DBTestCase.conversation_id == conv_id)
    )
    rows = result.all()
    
    # Generate CSV
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["test_id", "req_id", "title", "priority", "expected", "steps"])
    
    for t, req_id in rows:
        writer.writerow([
            t.test_id,
            req_id,  # Use the actual requirement ID (e.g., REQ001) not the UUID
            t.title,
            t.priority,
            t.expected,
            "; ".join(t.steps)
        ])
    
    output.seek(0)
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=tests.csv"}
    )


@generate_router.get("/coverage", response_model=CoverageReport)
async def get_coverage(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """
    Get test coverage report showing which requirements lack tests.
    SOLUTION C: Observability endpoint to identify coverage gaps.
    """
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    user_id = UUID(user["user_id"])
    
    # Verify conversation access
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id,
            Conversation.user_id == user_id
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get all requirements
    result = await db.execute(
        select(Requirement).where(Requirement.conversation_id == conv_id)
    )
    all_requirements = result.scalars().all()
    req_ids = {req.req_id for req in all_requirements}
    
    # Get all tests with their requirement IDs
    result = await db.execute(
        select(DBTestCase, Requirement.req_id)
        .join(Requirement, DBTestCase.requirement_id == Requirement.id)
        .where(DBTestCase.conversation_id == conv_id)
    )
    test_rows = result.all()
    
    # Track which requirements have tests
    covered_req_ids = {req_id for _, req_id in test_rows}
    uncovered_req_ids = sorted(list(req_ids - covered_req_ids))
    
    # Count tests by type and status
    manual_count = sum(1 for test, _ in test_rows if test.is_manual)
    auto_count = sum(1 for test, _ in test_rows if not test.is_manual)
    
    # Breakdown by status
    status_breakdown = {"pending": 0, "approved": 0, "rejected": 0}
    for test, _ in test_rows:
        status_breakdown[test.status] = status_breakdown.get(test.status, 0) + 1
    
    # Calculate coverage
    total_reqs = len(all_requirements)
    total_tests = len(test_rows)
    coverage_pct = (len(covered_req_ids) / total_reqs * 100) if total_reqs > 0 else 0.0
    
    return CoverageReport(
        total_requirements=total_reqs,
        total_tests=total_tests,
        total_manual_tests=manual_count,
        total_auto_tests=auto_count,
        uncovered_req_ids=uncovered_req_ids,
        coverage_percentage=round(coverage_pct, 2),
        breakdown_by_status=status_breakdown
    )


# ==================== INTERACTIVE TEST EDITING ENDPOINTS ====================

@router.get("", response_model=List[TestCaseResponse])
async def list_test_cases(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
    status: Optional[str] = None,  # Filter by status: pending, approved, rejected
):
    """List all test cases for a conversation with optional status filter."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    user_id = UUID(user["user_id"])
    
    # Verify conversation access
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id,
            Conversation.user_id == user_id
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Build query
    query = (
        select(DBTestCase, Requirement.req_id)
        .join(Requirement, DBTestCase.requirement_id == Requirement.id)
        .where(DBTestCase.conversation_id == conv_id)
    )
    
    # Apply status filter if provided
    if status:
        query = query.where(DBTestCase.status == status)
    
    query = query.order_by(DBTestCase.created_at)
    
    result = await db.execute(query)
    rows = result.all()
    
    # Convert to response model
    test_cases = []
    for test, req_id in rows:
        test_cases.append(TestCaseResponse(
            id=str(test.id),
            test_id=test.test_id,
            req_id=req_id,
            title=test.title,
            priority=test.priority,
            rtypes=test.rtypes or [],
            steps=test.steps or [],
            expected=test.expected,
            status=test.status,
            is_manual=test.is_manual,
            is_edited=test.is_edited,
            version=test.version,
            created_at=test.created_at.isoformat(),
            updated_at=test.updated_at.isoformat() if test.updated_at else test.created_at.isoformat()
        ))
    
    return test_cases


@router.get("/{test_uuid}", response_model=TestCaseResponse)
async def get_test_case(
    test_uuid: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Get a specific test case by UUID."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    test_id = UUID(test_uuid)
    
    result = await db.execute(
        select(DBTestCase, Requirement.req_id)
        .join(Requirement, DBTestCase.requirement_id == Requirement.id)
        .where(
            DBTestCase.id == test_id,
            DBTestCase.conversation_id == conv_id,
            _owned_by(user)
        )
    )
    row = result.first()
    
    if not row:
        raise HTTPException(status_code=404, detail="Test case not found")
    
    test, req_id = row
    
    return TestCaseResponse(
        id=str(test.id),
        test_id=test.test_id,
        req_id=req_id,
        title=test.title,
        priority=test.priority,
        rtypes=test.rtypes or [],
        steps=test.steps or [],
        expected=test.expected,
        status=test.status,
        is_manual=test.is_manual,
        is_edited=test.is_edited,
        version=test.version,
        created_at=test.created_at.isoformat(),
        updated_at=test.updated_at.isoformat() if test.updated_at else test.created_at.isoformat()
    )


@router.put("/{test_uuid}", response_model=TestCaseResponse)
async def update_test_case(
    test_uuid: str,
    update_data: TestCaseUpdate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Update a test case (marks as edited)."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    test_id = UUID(test_uuid)
    
    # Fetch test case
    result = await db.execute(
        select(DBTestCase).where(
            DBTestCase.id == test_id,
            DBTestCase.conversation_id == conv_id,
            _owned_by(user)
        )
    )
    test = result.scalar_one_or_none()
    
    if not test:
        raise HTTPException(status_code=404, detail="Test case not found")
    
    # Apply updates
    if update_data.title is not None:
        test.title = update_data.title
    if update_data.steps is not None:
        test.steps = update_data.steps
    if update_data.expected is not None:
        test.expected = update_data.expected
    if update_data.priority is not None:
        test.priority = update_data.priority
    
    # Mark as edited
    test.is_edited = True
    
    await db.commit()
    await db.refresh(test)
    
    # Get req_id for response
    result = await db.execute(
        select(Requirement.req_id).where(Requirement.id == test.requirement_id)
    )
    req_id = result.scalar_one()
    
    return TestCaseResponse(
        id=str(test.id),
        test_id=test.test_id,
        req_id=req_id,
        title=test.title,
        priority=test.priority,
        rtypes=test.rtypes or [],
        steps=test.steps or [],
        expected=test.expected,
        status=test.status,
        is_manual=test.is_manual,
        is_edited=test.is_edited,
        version=test.version,
        created_at=test.created_at.isoformat(),
        updated_at=test.updated_at.isoformat() if test.updated_at else test.created_at.isoformat()
    )


@router.post("/{test_uuid}/regenerate", response_model=TestCaseResponse)
async def regenerate_test_case(
    test_uuid: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Regenerate a single test case using LLM (increments version)."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    test_id = UUID(test_uuid)
    
    # Fetch test case and requirement
    result = await db.execute(
        select(DBTestCase, Requirement)
        .join(Requirement, DBTestCase.requirement_id == Requirement.id)
        .where(
            DBTestCase.id == test_id,
            DBTestCase.conversation_id == conv_id,
            _owned_by(user)
        )
    )
    row = result.first()
    
    if not row:
        raise HTTPException(status_code=404, detail="Test case not found")
    
    test, req = row
    
    # Generate new test case using LLM
    try:
        new_tests = await _llm_generate_test_cases(
            req_text=req.text,
            req_id=req.req_id,
            rtype=req.rtype_primary,
            priority=req.priority,
            max_tests=1
        )
        
        if new_tests:
            new_test = new_tests[0]
            test.title = new_test["title"]
            test.steps = new_test["steps"]
            test.expected = new_test["expected"]
            test.version += 1
            test.is_edited = False  # Reset edited flag since it's regenerated
            test.status = "pending"  # Reset to pending for review
        else:
            raise HTTPException(status_code=500, detail="LLM generation failed")
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Regeneration failed: {str(e)}")
    
    await db.commit()
    await db.refresh(test)
    
    return TestCaseResponse(
        id=str(test.id),
        test_id=test.test_id,
        req_id=req.req_id,
        title=test.title,
        priority=test.priority,
        rtypes=test.rtypes or [],
        steps=test.steps or [],
        expected=test.expected,
        status=test.status,
        is_manual=test.is_manual,
        is_edited=test.is_edited,
        version=test.version,
        created_at=test.created_at.isoformat(),
        updated_at=test.updated_at.isoformat() if test.updated_at else test.created_at.isoformat()
    )


@router.post("", response_model=TestCaseResponse)
async def create_manual_test_case(
    test_data: TestCaseCreate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Create a manual test case."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    user_id = UUID(user["user_id"])
    
    # Verify conversation access
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conv_id,
            Conversation.user_id == user_id
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Find the requirement by req_id
    result = await db.execute(
        select(Requirement).where(
            Requirement.conversation_id == conv_id,
            Requirement.req_id == test_data.req_id
        )
    )
    req = result.scalar_one_or_none()
    
    if not req:
        raise HTTPException(status_code=404, detail=f"Requirement {test_data.req_id} not found")
    
    result = await db.execute(
        select(DBTestCase.test_id).where(DBTestCase.conversation_id == conv_id)
    )
    test_id_str = _free_test_id(test_data.req_id, set(result.scalars().all()))
    
    # Create test case
    new_test = DBTestCase(
        conversation_id=conv_id,
        requirement_id=req.id,
        test_id=test_id_str,
        title=test_data.title,
        steps=test_data.steps,
        expected=test_data.expected,
        priority=test_data.priority,
        rtypes=req.rtypes or [],
        is_manual=True,
        status="pending",
        meta={"created_by": user["user_id"]}
    )
    
    db.add(new_test)
    await db.commit()
    await db.refresh(new_test)
    
    return TestCaseResponse(
        id=str(new_test.id),
        test_id=new_test.test_id,
        req_id=req.req_id,
        title=new_test.title,
        priority=new_test.priority,
        rtypes=new_test.rtypes or [],
        steps=new_test.steps or [],
        expected=new_test.expected,
        status=new_test.status,
        is_manual=new_test.is_manual,
        is_edited=new_test.is_edited,
        version=new_test.version,
        created_at=new_test.created_at.isoformat(),
        updated_at=new_test.updated_at.isoformat() if new_test.updated_at else new_test.created_at.isoformat()
    )


@router.put("/{test_uuid}/approve")
async def approve_test_case(
    test_uuid: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Approve a test case."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    test_id = UUID(test_uuid)
    
    result = await db.execute(
        select(DBTestCase).where(
            DBTestCase.id == test_id,
            DBTestCase.conversation_id == conv_id,
            _owned_by(user)
        )
    )
    test = result.scalar_one_or_none()
    
    if not test:
        raise HTTPException(status_code=404, detail="Test case not found")
    
    test.status = "approved"
    # A new dict: SQLAlchemy does not notice changes made inside the old one
    test.meta = {**(test.meta or {}), "approved_by": user["user_id"], "approved_at": _now()}
    
    await db.commit()
    
    return {"status": "approved", "test_id": test.test_id}


@router.put("/{test_uuid}/reject")
async def reject_test_case(
    test_uuid: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Reject a test case."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    test_id = UUID(test_uuid)
    
    result = await db.execute(
        select(DBTestCase).where(
            DBTestCase.id == test_id,
            DBTestCase.conversation_id == conv_id,
            _owned_by(user)
        )
    )
    test = result.scalar_one_or_none()
    
    if not test:
        raise HTTPException(status_code=404, detail="Test case not found")
    
    test.status = "rejected"
    test.meta = {**(test.meta or {}), "rejected_by": user["user_id"], "rejected_at": _now()}
    
    await db.commit()
    
    return {"status": "rejected", "test_id": test.test_id}


@router.delete("/{test_uuid}")
async def delete_test_case(
    test_uuid: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """Delete a test case."""
    if not x_conversation_id:
        raise HTTPException(status_code=400, detail="x-conversation-id header required")
    
    conv_id = UUID(x_conversation_id)
    test_id = UUID(test_uuid)
    
    result = await db.execute(
        select(DBTestCase).where(
            DBTestCase.id == test_id,
            DBTestCase.conversation_id == conv_id,
            _owned_by(user)
        )
    )
    test = result.scalar_one_or_none()
    
    if not test:
        raise HTTPException(status_code=404, detail="Test case not found")
    
    await db.delete(test)
    await db.commit()
    
    return {"message": "Test case deleted", "test_id": test.test_id}
