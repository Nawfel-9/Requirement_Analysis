# api/app/routers/ingest.py
from fastapi import APIRouter, UploadFile, File, HTTPException
from pydantic import BaseModel
from typing import List, Optional, Literal
from pathlib import Path
import os, re, json
from ..config import config
import yaml

router = APIRouter(prefix="/ingest", tags=["ingest"])

# -------- Pydantic schemas --------
class Anchor(BaseModel):
    kind: Literal["page", "paragraph"]
    value: int

class Requirement(BaseModel):
    id: str
    title: Optional[str] = None
    text: str
    rtype_primary: Literal[
        "functional","functional_safety","cybersecurity","timing_realtime",
        "diagnostics_obd_uds","interface_hmi","interfaces_ecu_networking",
        "performance","reliability_availability","environmental_emc",
        "compliance_regulatory","testing_validation","security_privacy","other"
    ] = "other"
    rtypes: List[str] = []   # all matched labels
    priority: Literal["must","should","may","unspecified"] = "unspecified"
    anchors: List[Anchor]


class IngestResult(BaseModel):
    doc_name: str
    total_reqs: int
    saved_path: str
    requirements: List[Requirement]

# -------- Utils: simple rules --------
REQ_LINE = re.compile(r"^\s*(REQ[-\s_:]?\d+)\b", re.IGNORECASE)
SHALL = re.compile(r"\b(shall|must)\b", re.IGNORECASE)
SHOULD = re.compile(r"\b(should|recommended)\b", re.IGNORECASE)
MAY = re.compile(r"\b(may|optional)\b", re.IGNORECASE)
_LEXICON_CACHE = None

TYPE_MAP = {
    "performance": re.compile(r"\b(latency|throughput|p95|performance|response time)\b", re.I),
    "security": re.compile(r"\b(auth|rbac|encrypt|tls|oauth|jwt|security)\b", re.I),
    "interface": re.compile(r"\b(ui|ux|api|endpoint|screen|button|field)\b", re.I),
}

def guess_priority(text: str) -> str:
    if SHALL.search(text): return "must"
    if SHOULD.search(text): return "should"
    if MAY.search(text): return "may"
    return "unspecified"

def load_type_lexicon(path: Path) -> dict:
    global _LEXICON_CACHE
    if _LEXICON_CACHE is not None:
        return _LEXICON_CACHE
    try:
        with open(path, "r", encoding="utf-8") as f:
            _LEXICON_CACHE = yaml.safe_load(f) or {}
    except FileNotFoundError:
        # Safe fallback: no labels → everything still works (just fewer rtypes)
        _LEXICON_CACHE = {}
    return _LEXICON_CACHE

def _kw_hits(s: str, kw: str) -> int:
    # escape special chars, allow phrases, and match word boundaries
    pat = r"\b" + re.escape(kw.lower()) + r"\b"
    return len(re.findall(pat, s))

def classify_types(text: str, lexicon: dict, top_k: int = 2, min_score: int = 2):
    s = text.lower()
    scores = {}
    for label, cfg in lexicon.items():
        weight = int(cfg.get("weight", 1))
        kws = cfg.get("keywords", [])
        raw_hits = sum(_kw_hits(s, kw) for kw in kws)
        score = raw_hits * weight
        if score >= min_score:
            scores[label] = score
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    labels = [l for l, _ in ranked[:top_k]]
    primary = labels[0] if labels else ("functional" if (SHALL.search(text) or SHOULD.search(text)) else "other")
    return primary, labels

def next_req_id(n: int) -> str:
    return f"REQ-{n:04d}"

# -------- Extractors --------
def extract_pdf(file_path: Path):
    from pypdf import PdfReader
    reader = PdfReader(str(file_path))
    chunks = []
    for i, page in enumerate(reader.pages):
        txt = page.extract_text() or ""
        for line in txt.splitlines():
            line = line.strip()
            if not line: 
                continue
            chunks.append({"text": line, "anchor": Anchor(kind="page", value=i+1)})
    return chunks

def extract_docx(file_path: Path):
    import docx
    doc = docx.Document(str(file_path))
    chunks = []
    for i, p in enumerate(doc.paragraphs):
        line = (p.text or "").strip()
        if not line:
            continue
        chunks.append({"text": line, "anchor": Anchor(kind="paragraph", value=i+1)})
    return chunks

def detect_requirements(chunks):
    """Very simple heuristic:
       - If a line starts with REQ-xxx → take it as a requirement.
       - Else, if line contains SHALL/SHOULD/MUST/MAY → treat as requirement.
    """
    reqs = []
    counter = 0
    pending = None

    for item in chunks:
        text = item["text"]
        anchor = item["anchor"]

        m = REQ_LINE.match(text)
        if m:
            # Start a new requirement block
            if pending:
                reqs.append(pending)
            counter += 1
            rid = m.group(1).upper().replace(" ", "").replace("_", "").replace(":", "-")
            pending = {
                "id": rid if re.search(r"\d", rid) else next_req_id(counter),
                "title": rid,
                "text": text,
                "anchors": [anchor],
            }
        elif SHALL.search(text) or SHOULD.search(text) or MAY.search(text):
            # Treat as a standalone requirement
            counter += 1
            rid = next_req_id(counter)
            reqs.append({
                "id": rid,
                "title": None,
                "text": text,
                "anchors": [anchor],
            })
        else:
            # If we’re inside a pending REQ- line, append context
            if pending:
                pending["text"] += " " + text
                pending["anchors"].append(anchor)

    if pending:
        reqs.append(pending)

    # Post-process: type & priority
    lexicon = load_type_lexicon(Path(config.storage_dir) / config.lexicon_file)
    for r in reqs:
        r["priority"] = guess_priority(r["text"])
        primary, labels = classify_types(r["text"], lexicon)
        r["rtype_primary"] = primary
        r["rtypes"] = labels


    return reqs

# -------- API endpoint --------
@router.post("", response_model=IngestResult)
async def ingest(file: UploadFile = File(...)):
    suffix = Path(file.filename).suffix.lower()
    if suffix not in [".pdf", ".docx"]:
        raise HTTPException(status_code=400, detail="Only .pdf or .docx supported")

    storage = Path(config.storage_dir)
    tmp_dir = storage / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    saved = tmp_dir / file.filename
    with saved.open("wb") as f:
        f.write(await file.read())

    # Extract
    if suffix == ".pdf":
        chunks = extract_pdf(saved)
    else:
        chunks = extract_docx(saved)

    # Detect requirements
    reqs = detect_requirements(chunks)

    # Normalize to Pydantic model
    req_models = [Requirement(
        id=r["id"],
        title=r.get("title"),
        text=r["text"],
        rtype_primary=r.get("rtype_primary", "other"),
        rtypes=r.get("rtypes", []),
        priority=r.get("priority", "unspecified"),
        anchors=r["anchors"],
    ) for r in reqs]

    # Save JSONL
    out_dir = storage
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "reqs.jsonl"
    with out_path.open("a", encoding="utf-8") as f:
        for r in req_models:
            f.write(r.model_dump_json() + "\n")

    return IngestResult(
        doc_name=file.filename,
        total_reqs=len(req_models),
        saved_path=str(out_path),
        requirements=req_models
    )
