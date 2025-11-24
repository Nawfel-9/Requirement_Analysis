# api/app/routers/ingest.py
from fastapi import APIRouter, UploadFile, File, HTTPException, Header
from pydantic import BaseModel
from typing import List, Optional, Literal, Tuple, Callable
from pathlib import Path
import os, re, json, hashlib, time
from ..config import config
from ..session import get_conversation_dir
from ..mlops import log_ingestion_run
import yaml

router = APIRouter(prefix="/ingest", tags=["ingest"])

# -------- Pydantic schemas --------
class Anchor(BaseModel):
    kind: Literal["page", "paragraph", "line"]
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
MODAL = re.compile(r"\b(shall|should|must|may)\b", re.IGNORECASE)

_LEXICON_CACHE = None
_ID_PATTERNS_CACHE = None
_GENERIC_ID_CFG = None

# Historical fallback map (still used if lexicon missing keywords)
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

def load_id_patterns(path: Path):
    global _ID_PATTERNS_CACHE, _GENERIC_ID_CFG
    if _ID_PATTERNS_CACHE is not None:
        return _ID_PATTERNS_CACHE, _GENERIC_ID_CFG

    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    except FileNotFoundError:
        cfg = {}

    pats = []
    for entry in cfg.get("patterns", []):
        rx = entry.get("regex")
        if not rx:
            continue
        pats.append(re.compile(rx, re.IGNORECASE))

    generic = cfg.get("generic", {})
    gen_rx = generic.get("regex")
    gen_enabled = bool(generic.get("enabled", False) and gen_rx)
    _ID_PATTERNS_CACHE = pats
    _GENERIC_ID_CFG = {
        "enabled": gen_enabled,
        "regex": re.compile(gen_rx, re.IGNORECASE) if gen_enabled else None,
    }
    return _ID_PATTERNS_CACHE, _GENERIC_ID_CFG

def extract_configured_id(line: str, patterns: List[re.Pattern]) -> str | None:
    for rx in patterns:
        m = rx.match(line)
        if m:
            return m.group(1).strip()
    return None

def extract_generic_id(line: str, gen_cfg: dict) -> str | None:
    if not gen_cfg.get("enabled") or not gen_cfg.get("regex"):
        return None
    m = gen_cfg["regex"].match(line)
    if not m:
        return None
    candidate = m.group(1).strip()
    # Heuristics to avoid gobbling headings:
    if 2 <= len(candidate) <= 40 and any(ch.isdigit() for ch in candidate):
        return candidate
    return None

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


def normalize_chunk_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def normalize_chunks(chunks: List[dict]) -> List[dict]:
    normalized = []
    for item in chunks:
        clean = normalize_chunk_text(item.get("text", ""))
        if not clean:
            continue
        normalized.append({"text": clean, "anchor": item["anchor"]})
    return normalized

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


def extract_plaintext(file_path: Path, anchor_kind: Literal["line"]) -> List[dict]:
    chunks = []
    with file_path.open("r", encoding="utf-8", errors="ignore") as f:
        for idx, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line:
                continue
            chunks.append({"text": line, "anchor": Anchor(kind=anchor_kind, value=idx)})
    return chunks


EXTRACTOR_REGISTRY: dict[str, Tuple[str, Callable[[Path], List[dict]]]] = {
    ".pdf": ("pdf", extract_pdf),
    ".docx": ("docx", extract_docx),
    ".txt": ("txt", lambda p: extract_plaintext(p, "line")),
    ".md": ("markdown", lambda p: extract_plaintext(p, "line")),
}


def get_extractor(file_suffix: str) -> Tuple[str, Callable[[Path], List[dict]]]:
    entry = EXTRACTOR_REGISTRY.get(file_suffix.lower())
    if entry:
        return entry
    raise HTTPException(status_code=400, detail=f"Unsupported file type '{file_suffix}'. Provide one of {', '.join(EXTRACTOR_REGISTRY.keys())}.")

def detect_requirements(chunks):
    """
    Generalized heuristic:

    1) If a line starts with a configured ID pattern (from id_patterns.yaml) → new requirement.
    2) Else, if a line starts with a generic ID-like token → new requirement.
    3) Else, if a line contains SHALL/SHOULD/MUST/MAY (modal) → new requirement (auto ID).
    4) Otherwise, treat as continuation of the current requirement (if any).

    Notes:
    - Does NOT require modals when an ID is present.
    - Falls back to AUTO-xxxx IDs when no explicit ID exists.
    """

    # ----- load configurable ID patterns (cached) -----
    id_cfg_path = Path(config.storage_dir) / "id_patterns.yaml"
    patterns, generic_cfg = load_id_patterns(id_cfg_path)

    MODAL = re.compile(r"\b(shall|should|must|may)\b", re.IGNORECASE)

    def clean_body(line: str, rid: str) -> str:
        # If the line literally starts with the ID token, strip it out of the body.
        lt = line.lstrip()
        if lt.upper().startswith(rid.upper()):
            # remove first token only
            parts = lt.split(maxsplit=1)
            if len(parts) == 2:
                return parts[1].strip()
            return ""
        return line.strip()

    reqs: list[dict] = []
    pending: dict | None = None
    counter = 0

    for item in chunks:
        text = (item["text"] or "").strip()
        if not text:
            continue
        anchor = item["anchor"]

        # 1) Try explicit ID patterns
        rid = extract_configured_id(text, patterns)

        # 2) Else generic ID-like prefix
        if not rid:
            rid = extract_generic_id(text, generic_cfg)

        if rid:
            # close previous requirement
            if pending:
                reqs.append(pending)

            counter += 1
            body = clean_body(text, rid) or text
            pending = {
                "id": rid,
                "title": rid,
                "text": body,
                "anchors": [anchor],
            }
            continue

        # 3) No ID: use modals as a strong signal for a new requirement
        if MODAL.search(text):
            # close previous requirement (if any)
            if pending:
                reqs.append(pending)

            counter += 1
            auto_id = f"AUTO-{counter:04d}"
            pending = {
                "id": auto_id,
                "title": None,
                "text": text,
                "anchors": [anchor],
            }
            continue

        # 4) Otherwise: continuation of current requirement text
        if pending:
            pending["text"] += " " + text
            pending["anchors"].append(anchor)
        # if no pending: treat as noise/heading, ignore

    # flush last pending
    if pending:
        reqs.append(pending)

    # ----- Post-process: type & priority -----
    lexicon = load_type_lexicon(Path(config.storage_dir) / config.lexicon_file)
    for r in reqs:
        r["priority"] = guess_priority(r["text"])
        primary, labels = classify_types(r["text"], lexicon)
        r["rtype_primary"] = primary
        r["rtypes"] = labels

    return reqs


def append_ingest_metadata(base_dir: Path, entry: dict):
    meta_path = base_dir / "ingest_metadata.jsonl"
    base_dir.mkdir(parents=True, exist_ok=True)
    with meta_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

# -------- API endpoint --------
@router.post("", response_model=IngestResult)
async def ingest(
    file: UploadFile = File(...),
    x_session_id: str | None = Header(default=None),
    x_conversation_id: str | None = Header(default=None),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file is missing a filename.")

    start_time = time.time()
    base = get_conversation_dir(x_session_id, x_conversation_id)
    tmp_dir = base / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    saved = tmp_dir / file.filename
    hasher = hashlib.sha256()
    size_bytes = 0
    with saved.open("wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            size_bytes += len(chunk)
            f.write(chunk)
            hasher.update(chunk)
    file_hash = hasher.hexdigest()

    suffix = Path(file.filename).suffix.lower()

    parser_name, extractor = get_extractor(suffix)
    chunks = normalize_chunks(extractor(saved))
    chunk_count = len(chunks)
    if chunk_count == 0:
        raise HTTPException(status_code=400, detail="No textual content detected in the uploaded file.")

    # Detect requirements
    reqs = detect_requirements(chunks)

    # Normalize to Pydantic model
    req_models = [
        Requirement(
            id=r["id"],
            title=r.get("title"),
            text=r["text"],
            rtype_primary=r.get("rtype_primary", "other"),
            rtypes=r.get("rtypes", []),
            priority=r.get("priority", "unspecified"),
            anchors=r["anchors"],
        )
        for r in reqs
    ]

    # Save JSONL into this session's directory
    out_dir = base
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "reqs.jsonl"

    # append so multiple uploads in same session accumulate
    with out_path.open("a", encoding="utf-8") as f:
        for r in req_models:
            f.write(r.model_dump_json() + "\n")

    result = IngestResult(
        doc_name=file.filename,
        total_reqs=len(req_models),
        saved_path=str(out_path),
        requirements=req_models,
    )

    log_ingestion_run(file.filename, len(req_models), out_path)

    metadata_entry = {
        "doc_name": file.filename,
        "parser": parser_name,
        "sha256": file_hash,
        "size_bytes": size_bytes,
        "chunk_count": chunk_count,
        "requirements": len(req_models),
        "saved_path": str(out_path),
        "elapsed_sec": round(time.time() - start_time, 3),
        "timestamp": time.time(),
    }
    append_ingest_metadata(base, metadata_entry)

    return result
