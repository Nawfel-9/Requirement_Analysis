"""Writes test cases for a requirement, with the model or from templates."""
from . import llm_client
from .models import Requirement

# Advice given to the model, chosen by the first word found in the type of the requirement.
GUIDANCE = [
    (("safety",), """DOMAIN: Safety-Critical Systems
- Consider safety integrity levels (ASIL, SIL, DAL)
- Include fault injection and failure mode testing
- Verify fault detection time and safe state transitions
- Test diagnostic coverage and redundancy mechanisms
- Include hazard mitigation verification"""),
    (("security",), """DOMAIN: Security & Cybersecurity
- Test authentication and authorization mechanisms
- Verify encryption (in-transit and at-rest)
- Include penetration testing scenarios
- Test input validation and sanitization (SQL injection, XSS)
- Verify secure defaults and least privilege"""),
    (("timing", "performance", "realtime"), """DOMAIN: Performance & Real-Time
- Measure actual latency/throughput with precise instrumentation
- Test under various load conditions (idle, typical, peak, stress)
- Verify response time requirements and jitter
- Include scalability testing (concurrent users/requests)
- Record percentile measurements (P50, P95, P99)"""),
    (("usability", "interface", "hmi"), """DOMAIN: Usability & User Interface
- Test user workflows end-to-end
- Verify responsive design (mobile/tablet/desktop)
- Test accessibility (WCAG, keyboard navigation, screen readers)
- Include error message clarity and guidance
- Verify visual consistency and readability"""),
    (("reliability", "availability"), """DOMAIN: Reliability & Availability
- Test error handling and recovery mechanisms
- Verify failover and redundancy
- Include stress testing and endurance testing
- Test graceful degradation under failures
- Verify data consistency and backup/restore"""),
    (("compatibility", "integration"), """DOMAIN: Compatibility & Integration
- Test with different versions/platforms
- Verify API contract compliance
- Include backward/forward compatibility testing
- Test data format conversions
- Verify protocol compliance and interoperability"""),
    (("compliance", "regulatory"), """DOMAIN: Regulatory Compliance
- Reference specific regulation/standard clauses
- Measure against regulatory limits/thresholds
- Test across required operating conditions
- Document evidence for audits/certification
- Verify traceability to requirements"""),
    (("maintainability", "diagnostic"), """DOMAIN: Maintainability & Diagnostics
- Test logging and monitoring capabilities
- Verify error reporting and diagnostic data
- Include testability (unit test, integration test hooks)
- Test configuration management
- Verify documentation accuracy"""),
]
DEFAULT_GUIDANCE = """DOMAIN: Functional Testing
- Verify the specific functionality described
- Test normal/happy path operation
- Include boundary value analysis and edge cases
- Test error handling and invalid inputs
- Verify state transitions and data flow"""

# Steps and expected result of a normal, a boundary and an error test.
TEMPLATE_TITLES = ["Normal Operation", "Boundary Condition", "Error Handling"]
TEMPLATES = {
    "interface_hmi": [
        (
            [
                "Launch the application in normal mode.",
                "Authenticate with a valid user account.",
                "Verify that the UI displays all required elements as described: {text}",
                "Confirm visual layout matches specification.",
            ],
            "HMI displays all required elements correctly as specified in the requirement.",
        ),
        (
            [
                "Launch the application in low-resolution display mode.",
                "Authenticate with a valid user account.",
                "Verify that UI elements adapt correctly for the requirement: {text}",
                "Check that all controls remain accessible.",
            ],
            "HMI adapts to different display conditions while maintaining requirement compliance.",
        ),
        (
            [
                "Launch the application.",
                "Attempt to access HMI without authentication.",
                "Verify proper error handling for: {text}",
                "Confirm unauthorized access is prevented.",
            ],
            "HMI properly restricts access and shows appropriate error messages.",
        ),
    ],
    "cybersecurity": [
        (
            [
                "Prepare valid test certificates and cryptographic keys.",
                "Perform the secure operation described in: {text}",
                "Verify successful authentication and encryption.",
                "Confirm no plaintext data is transmitted.",
            ],
            "Operation completes successfully using secure mechanisms as specified.",
        ),
        (
            [
                "Prepare expired or weak test certificates.",
                "Attempt the operation described in: {text}",
                "Verify that weak credentials are rejected.",
                "Confirm appropriate security warnings are logged.",
            ],
            "System rejects weak security credentials and logs security events.",
        ),
        (
            [
                "Prepare test environment without proper certificates.",
                "Attempt the operation described in: {text}",
                "Verify that the operation fails securely.",
                "Confirm no fallback to insecure mode occurs.",
            ],
            "System fails securely when security requirements cannot be met.",
        ),
    ],
    "timing": [
        (
            [
                "Prepare system in idle state with no background load.",
                "Execute the operation described in: {text}",
                "Measure execution time using high-precision timer.",
                "Verify timing meets the specified threshold.",
            ],
            "Operation completes within the specified time constraint under normal conditions.",
        ),
        (
            [
                "Prepare system under moderate background load (50% CPU).",
                "Execute the operation described in: {text}",
                "Measure execution time under load conditions.",
                "Verify timing requirement is still met.",
            ],
            "Operation meets timing requirements even under moderate system load.",
        ),
        (
            [
                "Prepare system under maximum specified load.",
                "Execute the operation described in: {text}",
                "Measure execution time at system capacity.",
                "Verify behavior at performance boundary.",
            ],
            "Operation behavior at maximum load is understood and acceptable.",
        ),
    ],
    "default": [
        (
            [
                "Prepare system in a clean, known initial state.",
                "Execute the requirement: {text}",
                "Observe and record all system outputs, logs, and state changes.",
                "Verify behavior matches expected outcome.",
            ],
            "System behavior fully matches the requirement specification with no unexpected side effects.",
        ),
        (
            [
                "Prepare system with edge-case input conditions.",
                "Execute the requirement with boundary values: {text}",
                "Observe system behavior at operational limits.",
                "Verify graceful handling of edge cases.",
            ],
            "System handles edge cases and boundary conditions appropriately.",
        ),
        (
            [
                "Prepare system in error-prone state (low resources, invalid config).",
                "Attempt to execute: {text}",
                "Observe error handling and recovery mechanisms.",
                "Verify system fails safely and logs errors.",
            ],
            "System demonstrates robust error handling and fails safely when requirements cannot be met.",
        ),
    ],
}


def guidance_for(requirement_type: str) -> str:
    return next((text for words, text in GUIDANCE if any(word in requirement_type for word in words)), DEFAULT_GUIDANCE)


def write_from_template(requirement: Requirement, count: int, start: int = 0) -> list[dict]:
    """Different tests of the same requirement. start is the number of tests it already has."""
    kind = requirement.rtype_primary
    templates = TEMPLATES[next((name for name in TEMPLATES if name in kind), "default")]
    tests = []
    for index in range(start, start + count):
        steps, expected = templates[index % 3]
        tests.append({
            "title": f"Test {requirement.req_id}: {TEMPLATE_TITLES[index % 3]}",
            "steps": [step.replace("{text}", requirement.text) for step in steps],
            "expected": expected,
        })
    return tests


async def write_with_model(requirement: Requirement, count: int) -> list[dict]:
    """Raises an error when the model is offline or gives nothing usable."""
    prompt = f"""You are an expert automotive software test engineer. Generate {count} detailed, actionable test case(s) for the following requirement.

REQUIREMENT:
- ID: {requirement.req_id}
- Type: {requirement.rtype_primary}
- Priority: {requirement.priority}
- Text: {requirement.text}

{guidance_for(requirement.rtype_primary)}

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

Generate {count} high-quality test case(s):"""

    tests = []
    for item in llm_client.find_json(await llm_client.generate(prompt), list)[:count]:
        steps = item.get("steps") or []
        if isinstance(steps, str):
            steps = [step.strip() for step in steps.splitlines() if step.strip()]
        if item.get("test_data"):
            steps = [f"Test data: {item['test_data']}", *steps]
        if steps and item.get("title") and item.get("expected"):
            tests.append({"title": item["title"], "steps": steps, "expected": item["expected"]})
    if not tests:
        raise ValueError("The model wrote no usable test case")
    return tests
