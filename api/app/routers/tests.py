# api/app/routers/tests.py
from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse, PlainTextResponse, Response
from pydantic import BaseModel
from typing import List, Dict, Any, Literal
from pathlib import Path
from ..config import config
from ..session import get_conversation_dir
import json, hashlib, io, csv, httpx
from openpyxl import Workbook

router = APIRouter(prefix="/generate-tests", tags=["tests"])

# -------- Schemas --------
class GenerateRequest(BaseModel):
    max_per_req: int = 1
    use_llm: bool = False            # LLM: toggle richer steps/expected
    temperature: float = 0.2         # LLM: small knob (ignored if use_llm=False)

class TestCase(BaseModel):
    id: str
    req_id: str
    title: str
    priority: Literal["must","should","may","unspecified"] = "unspecified"
    rtypes: List[str] = []
    steps: List[str]
    expected: str

class GenerateResult(BaseModel):
    total_requirements: int
    total_tests: int
    coverage_req_to_test: float
    tests_path: str
    traceability: Dict[str, List[str]]  # REQ -> [TEST ids]

# -------- Helpers --------
def _load_reqs(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in path.open(encoding="utf-8")] if path.exists() else []

def _hash_to_num(s: str) -> int:
    import hashlib
    return int(hashlib.md5(s.encode("utf-8")).hexdigest()[:6], 16)

def _test_id_for(req_id: str, idx: int = 1) -> str:
    return f"TEST-{req_id.replace('REQ-','')}-{idx:02d}"

def _template_for(req: Dict[str, Any]) -> Dict[str, Any]:
    text = req.get("text", "").strip()
    rtypes = req.get("rtypes", [])
    pri = req.get("priority", "unspecified")
    rt = (rtypes[0] if rtypes else req.get("rtype_primary", "other")).lower()

    if "interface_hmi" in rt:
        steps = [
            "Launch the application.",
            "Authenticate with a valid user.",
            "Navigate to the HMI main screen.",
            f"Verify UI elements related to: \"{text[:120]}\"."
        ]
        expected = "HMI displays required elements/behavior as specified; no visual/functional defects."
    elif "cybersecurity" in rt:
        steps = [
            "Prepare test certificates/keys as needed.",
            "Perform the operation described by the requirement.",
            "Observe secure channel / cryptographic control (TLS, encryption)."
        ]
        expected = "Operation succeeds only via required secure mechanism; insecure paths are blocked."
    elif ("timing_realtime" in rt) or ("performance" in rt):
        steps = [
            "Set nominal load conditions.",
            f"Trigger the described action: \"{text[:120]}\" over N=100 iterations.",
            "Measure latency and jitter."
        ]
        expected = "Latency and jitter remain within specified thresholds."
    elif "diagnostics_obd_uds" in rt:
        steps = [
            "Connect UDS-capable diagnostic tool to ECU.",
            "Send the specified service request (e.g., ReadDataByIdentifier).",
            "Capture and verify response."
        ]
        expected = "Response complies with specified UDS/OBD service format and values."
    elif "interfaces_ecu_networking" in rt:
        steps = [
            "Connect to specified network (CAN/LIN/FlexRay/DoIP).",
            "Send/receive described frames/messages.",
            "Verify arbitration IDs, payloads, timing."
        ]
        expected = "Messages conform to specified interface (IDs, payload, timing) without errors."
    else:
        steps = [
            "Prepare system in a clean state.",
            f"Execute behavior described: \"{text[:120]}\".",
            "Observe outputs, side effects, and logs."
        ]
        expected = "Observed behavior matches the requirement; no unintended side effects."

    return {"steps": steps, "expected": expected, "priority": pri, "rtypes": rtypes}

async def _llm_steps(req_text: str) -> Dict[str, Any]:
    prompt = (
        "You are a test engineer. Produce concise test steps (3-6 bullet points) and an expected result "
        "for the following requirement. Do not invent external context. Keep it neutral, verifiable, and atomic.\n\n"
        f"REQUIREMENT:\n{req_text}\n\n"
        'FORMAT (JSON): {"steps": ["..."], "expected": "..."}\n'
    )
    async with httpx.AsyncClient() as client:
        r = await client.post(
            "http://ollama:11434/api/generate",
            json={"model": config.model, "prompt": prompt, "stream": False},
            timeout=120,
        )
        data = r.json().get("response", "").strip()

    # Try JSON parse first
    steps, expected = None, None
    try:
        import json as _json
        start, end = data.find("{"), data.rfind("}")
        if start != -1 and end != -1 and end > start:
            obj = _json.loads(data[start:end+1])

            raw_steps = obj.get("steps", [])
            if isinstance(raw_steps, str):
                # single string -> split by bullets/newlines
                raw_steps = [s.strip("-• ").strip() for s in raw_steps.splitlines() if s.strip()]
            elif not isinstance(raw_steps, list):
                raw_steps = []

            # ensure list[str]
            steps = [str(s).strip() for s in raw_steps if str(s).strip()][:6] or None

            raw_expected = obj.get("expected", "")
            # ensure string (dict/list -> JSON string)
            if isinstance(raw_expected, (dict, list)):
                raw_expected = _json.dumps(raw_expected, ensure_ascii=False)
            expected = str(raw_expected).strip() or None
    except Exception:
        pass

    # Fallback: parse from plain text
    if steps is None:
        lines = [ln.strip("-• ").strip() for ln in data.splitlines() if ln.strip()]
        steps = [ln for ln in lines if len(ln) <= 180][:5] or ["Derive step from requirement."]

    if expected is None:
        expected = "Expected behavior matches requirement without side effects."

    return {"steps": steps, "expected": expected}


# -------- Endpoint: Generate tests --------
@router.post("", response_model=GenerateResult)
async def generate_tests(body: GenerateRequest,x_session_id: str | None = Header(default=None),x_conversation_id: str | None = Header(default=None)):

    base = get_conversation_dir(x_session_id, x_conversation_id)
    reqs_path  = base / "reqs.jsonl"
    tests_path = base / "tests.jsonl"

    raw = _load_reqs(reqs_path)
    if not raw:
        return GenerateResult(
            total_requirements=0, total_tests=0, coverage_req_to_test=0.0,
            tests_path=str(tests_path), traceability={}
        )

    # --- DEDUPE: prefer REQ id, fallback to text hash ---
    uniq: Dict[str, Dict[str, Any]] = {}
    for r in raw:
        key = (r.get("id") or f"REQ-{_hash_to_num(r.get('text','')):06d}")
        if key not in uniq:   # keep first occurrence
            uniq[key] = r

    reqs = list(uniq.values())              # unique REQs only
    unique_count = len(reqs)

    tests: List[TestCase] = []
    trace: Dict[str, List[str]] = {}

    # 1 test per unique REQ
    for req in reqs:
        req_id = req.get("id") or f"REQ-{_hash_to_num(req.get('text','')):06d}"
        tid    = _test_id_for(req_id, 1)

        base = _template_for(req)
        steps = base["steps"]
        expected = base["expected"]

        # Optional LLM enrichment (robust)
        # LLM override (optional)
        if body.use_llm:
            try:
                enriched = await _llm_steps(req.get("text",""))
                es = enriched.get("steps")
                ee = enriched.get("expected")

                # --- Force correct types for safety ---
                if isinstance(es, str):
                    es = [s.strip("-• ").strip() for s in es.splitlines() if s.strip()]
                if not isinstance(es, list):
                    es = []
                steps = [str(s).strip() for s in es if str(s).strip()] or steps

                if isinstance(ee, (dict, list)):
                    import json as _json
                    ee = _json.dumps(ee, ensure_ascii=False)
                if isinstance(ee, (int, float)):
                    ee = str(ee)
                if isinstance(ee, str) and ee.strip():
                    expected = ee.strip()
            except Exception:
                pass


        tc = TestCase(
            id=tid, req_id=req_id, title=f"Verify: {req_id}",
            priority=base["priority"], rtypes=base["rtypes"],
            steps=steps, expected=expected
        )
        tests.append(tc)
        trace[req_id] = [tid]   # exactly one test id per REQ

    # Write tests.jsonl (overwrite)
    with tests_path.open("w", encoding="utf-8") as f:
        for t in tests:
            f.write(t.model_dump_json() + "\n")

    coverage = round((len(tests) / max(unique_count, 1)) * 100.0, 2)

    return GenerateResult(
        total_requirements=unique_count,
        total_tests=len(tests),
        coverage_req_to_test=coverage,
        tests_path=str(tests_path),
        traceability=trace
    )


# ---------------- EXPORTS ----------------

def _load_tests(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in path.open(encoding="utf-8")] if path.exists() else []

def _stream_csv(rows: List[Dict[str, Any]], fieldnames: List[str]) -> StreamingResponse:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fieldnames})
    buf.seek(0)
    return StreamingResponse(buf, media_type="text/csv")

# CSV: /export/tests.csv
@router.get("/export/tests.csv")
def export_tests_csv(x_session_id: str | None = Header(default=None),
                     x_conversation_id: str | None = Header(default=None)):
    base = get_conversation_dir(x_session_id, x_conversation_id)
    tests = _load_tests(base / "tests.jsonl")

    # flatten steps into numbered columns for simplicity
    rows = []
    for t in tests:
        row = {
            "test_id": t.get("id"),
            "req_id": t.get("req_id"),
            "title": t.get("title"),
            "priority": t.get("priority", "unspecified"),
            "rtypes": ";".join(t.get("rtypes", [])),
            "expected": t.get("expected",""),
        }
        steps = t.get("steps", [])
        for i, s in enumerate(steps[:6], start=1):
            row[f"step_{i}"] = s
        rows.append(row)

    fields = ["test_id","req_id","title","priority","rtypes","expected",
              "step_1","step_2","step_3","step_4","step_5","step_6"]
    return _stream_csv(rows, fields)

# CSV: /export/trace.csv (REQ ↔ TEST pairs)
@router.get("/export/trace.xlsx")
def export_trace_xlsx(x_session_id: str | None = Header(default=None),
                      x_conversation_id: str | None = Header(default=None)):
    base  = get_conversation_dir(x_session_id, x_conversation_id)
    tests = _load_tests(base / "tests.jsonl")

    wb = Workbook()
    ws1 = wb.active
    ws1.title = "Tests"
    ws1.append(["test_id","req_id","title","priority","rtypes","expected","steps"])
    for t in tests:
        ws1.append([
            t.get("id"),
            t.get("req_id"),
            t.get("title"),
            t.get("priority", "unspecified"),
            ";".join(t.get("rtypes", [])),
            t.get("expected", ""),
            " | ".join(t.get("steps", [])),
        ])

    ws2 = wb.create_sheet("Trace")
    ws2.append(["req_id", "test_id"])
    for t in tests:
        ws2.append([t.get("req_id"), t.get("id")])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="traceability.xlsx"'},
    )
