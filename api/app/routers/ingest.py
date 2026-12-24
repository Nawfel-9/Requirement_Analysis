# api/app/routers/ingest.py
"""
Database-backed version of ingest router.
Replaces JSONL file storage with PostgreSQL.
Now supports ASYNCHRONOUS ingestion via BackgroundTasks.
"""
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Header, BackgroundTasks
from pydantic import BaseModel
from typing import List, Optional, Literal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pathlib import Path
import re, json, hashlib, time
import yaml

from ..config import config
from ..database import get_db, get_db_context
from ..auth import get_current_user
from ..models import Conversation, Document, Requirement as DBRequirement, IngestionRun, Embedding as DBEmbedding
from uuid import UUID
import uuid

router = APIRouter(prefix="/ingest", tags=["ingest"])

# -------- Pydantic schemas (API layer) --------
class Anchor(BaseModel):
    kind: Literal["page", "paragraph", "line"]
    value: int

class RequirementResponse(BaseModel):
    id: str
    title: Optional[str] = None
    text: str
    rtype_primary: str = "other"
    rtypes: List[str] = []
    priority: Literal["must","should","may","unspecified"] = "unspecified"
    anchors: List[Anchor]

class IngestResult(BaseModel):
    message: str
    conversation_id: str
    status: str = "processing"

# -------- Same utility functions as original --------
REQ_LINE = re.compile(r"^\s*(REQ[-\s_:]?\d+)\b", re.IGNORECASE)
SHALL = re.compile(r"\b(shall|must)\b", re.IGNORECASE)
SHOULD = re.compile(r"\b(should|recommended)\b", re.IGNORECASE)
MAY = re.compile(r"\b(may|optional)\b", re.IGNORECASE)
MODAL = re.compile(r"\b(shall|should|must|may)\b", re.IGNORECASE)

# Module-level cache for lexicon
_LEXICON_CACHE = None
# Module-level cache for ID patterns
_ID_PATTERNS_CACHE = None

def load_type_lexicon(path: Path) -> dict:
    global _LEXICON_CACHE
    if _LEXICON_CACHE is not None:
        return _LEXICON_CACHE
    try:
        with open(path, "r", encoding="utf-8") as f:
            _LEXICON_CACHE = yaml.safe_load(f) or {}
    except FileNotFoundError:
        _LEXICON_CACHE = {}
    return _LEXICON_CACHE

def _kw_hits(s: str, kw: str) -> int:
    pat = r"\b" + re.escape(kw.lower()) + r"\b"
    return len(re.findall(pat, s))

def classify_types(text: str, lexicon: dict, top_k: int = 2, min_score: int = 2):
    """Keyword-based classification using lexicon."""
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

async def _llm_classify_requirement(text: str) -> tuple[str, list[str]]:
    """
    LLM-based requirement classification (domain-agnostic).
    
    Uses LLM to classify requirements without needing domain-specific lexicons.
    Works for any domain automatically.
    
    Returns:
        (primary_category, all_categories)
    """
    prompt = f"""Classify this requirement into 1-3 categories.

REQUIREMENT:
{text}

CATEGORIES (choose the most relevant):
- functional: Core features, capabilities, behaviors
- performance: Speed, throughput, latency, scalability
- security: Authentication, authorization, encryption, vulnerabilities
- usability: User experience, accessibility, ease of use
- reliability: Availability, fault tolerance, error handling
- maintainability: Code quality, documentation, testability
- compatibility: Integration, cross-platform, interoperability
- compliance: Standards, regulations, legal requirements
- safety: Hazard prevention, fault detection, fail-safe mechanisms
- timing: Real-time constraints, deadlines, response times

RETURN FORMAT (JSON only, no explanation):
{{
  "primary": "most_relevant_category",
  "all": ["category1", "category2"]
}}

JSON:"""

    try:
        from app.llm_client import get_llm_client
        llm = get_llm_client()
        
        result = await llm.generate(prompt, stream=False)
        response_text = result.get("response", "")
        
        # Parse JSON from response
        import json
        match = re.search(r'\{.*\}', response_text, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
            primary = data.get("primary", "functional")
            all_categories = data.get("all", [primary])
            
            # Validate categories
            valid_categories = {
                "functional", "performance", "security", "usability",
                "reliability", "maintainability", "compatibility", 
                "compliance", "safety", "timing"
            }
            
            primary = primary if primary in valid_categories else "functional"
            all_categories = [c for c in all_categories if c in valid_categories]
            
            if not all_categories:
                all_categories = [primary]
            
            return primary, all_categories
    
    except Exception as e:
        print(f"⚠️ LLM classification failed: {e}")
    
    # Fallback: simple heuristic
    if SHALL.search(text) or SHOULD.search(text):
        return "functional", ["functional"]
    return "other", ["other"]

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


def load_id_patterns() -> List[re.Pattern]:
    """
    Load requirement ID patterns from id_patterns.yaml.
    Returns compiled regex patterns for requirement ID detection.
    """
    global _ID_PATTERNS_CACHE
    if _ID_PATTERNS_CACHE is not None:
        return _ID_PATTERNS_CACHE
    
    patterns = []
    patterns_file = Path(config.storage_dir) / "id_patterns.yaml"
    
    # Fallback to assets directory
    if not patterns_file.exists():
        patterns_file = Path(__file__).parent.parent.parent.parent / "assets" / "id_patterns.yaml"
    
    try:
        with open(patterns_file, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        
        # Load named patterns
        for pattern_cfg in data.get("patterns", []):
            regex_str = pattern_cfg.get("regex")
            if regex_str:
                try:
                    patterns.append(re.compile(regex_str, re.IGNORECASE))
                except re.error as e:
                    print(f"⚠️ Invalid pattern '{pattern_cfg.get('name')}': {e}")
        
        # Load generic fallback pattern if enabled
        generic = data.get("generic", {})
        if generic.get("enabled", False) and generic.get("regex"):
            try:
                patterns.append(re.compile(generic["regex"], re.IGNORECASE | re.MULTILINE))
            except re.error as e:
                print(f"⚠️ Invalid generic pattern: {e}")
                
    except FileNotFoundError:
        print(f"⚠️ id_patterns.yaml not found at {patterns_file}")
    except Exception as e:
        print(f"⚠️ Error loading ID patterns: {e}")
    
    # Always include standard REQ-XXX pattern as fallback
    if not patterns:
        patterns.append(re.compile(r"\b(REQ[-_]?\d+)\b", re.IGNORECASE))
    
    _ID_PATTERNS_CACHE = patterns
    return patterns


def _looks_like_requirement(text: str) -> bool:
    """A sentence with shall, should, must or may, long enough to state something."""
    return bool(MODAL.search(text)) and len(text) > 30


def _detect_requirements_regex(chunks: List[dict], extra_patterns: List[re.Pattern] = None) -> List[dict]:
    """
    Detect requirements from chunks using regex patterns.
    
    Strategy:
    1. Load ID patterns from config + any LLM-discovered patterns
    2. Scan each chunk for requirement IDs
    3. Group consecutive chunks under the same requirement ID
    4. For chunks without IDs, check if they contain modal verbs (shall/must/should/may)
       and treat them as implicit requirements with auto-generated IDs
    
    Args:
        chunks: List of {"text": str, "anchor": Anchor} dicts
        extra_patterns: Additional regex patterns (e.g., from LLM discovery)
    
    Returns:
        List of requirement dicts with keys: id, text, anchors, priority, title
    """
    patterns = load_id_patterns()
    if extra_patterns:
        patterns = patterns + extra_patterns
    
    requirements = []
    current_req = None
    auto_id_counter = 1
    seen_ids = set()
    
    for chunk in chunks:
        text = chunk["text"]
        anchor = chunk["anchor"]
        
        # Try to find a requirement ID in this chunk
        found_id = None
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                found_id = match.group(1).strip().upper()
                # Normalize common ID formats
                found_id = re.sub(r"[\s_]+", "-", found_id)
                break
        
        if found_id:
            # Save previous requirement if exists
            if current_req and current_req["text"].strip():
                requirements.append(current_req)
            
            # Handle duplicate IDs by appending suffix
            original_id = found_id
            suffix = 1
            while found_id in seen_ids:
                found_id = f"{original_id}-{suffix}"
                suffix += 1
            seen_ids.add(found_id)
            
            # Determine priority from text
            priority = "unspecified"
            if SHALL.search(text):
                priority = "must"
            elif SHOULD.search(text):
                priority = "should"
            elif MAY.search(text):
                priority = "may"
            
            # Start new requirement
            current_req = {
                "id": found_id,
                "title": found_id,
                "text": text,
                "anchors": [anchor],
                "priority": priority,
            }
        elif current_req and not (current_req.get("auto") and _looks_like_requirement(text)):
            # Continuation of current requirement - append text
            current_req["text"] += " " + text
            if anchor not in current_req["anchors"]:
                current_req["anchors"].append(anchor)
            # Update priority if stronger modal found
            if current_req["priority"] == "unspecified":
                if SHALL.search(text):
                    current_req["priority"] = "must"
                elif SHOULD.search(text):
                    current_req["priority"] = "should"
                elif MAY.search(text):
                    current_req["priority"] = "may"
        else:
            # No ID found, and nothing with an ID to continue
            if _looks_like_requirement(text):
                if current_req:
                    requirements.append(current_req)
                # Create auto-generated requirement
                auto_id = f"AUTO-{auto_id_counter:04d}"
                auto_id_counter += 1
                
                priority = "unspecified"
                if SHALL.search(text):
                    priority = "must"
                elif SHOULD.search(text):
                    priority = "should"
                elif MAY.search(text):
                    priority = "may"
                
                current_req = {
                    "id": auto_id,
                    "auto": True,
                    "title": auto_id,
                    "text": text,
                    "anchors": [anchor],
                    "priority": priority,
                }
    
    # Don't forget the last requirement
    if current_req and current_req["text"].strip():
        requirements.append(current_req)
    
    # Clean up requirement texts
    for req in requirements:
        req["text"] = normalize_chunk_text(req["text"])
    
    print(f"📊 Regex detection found {len(requirements)} requirements")
    return requirements

# -------- Extractors (same as original) --------
def extract_pdf(file_path: Path):
    from pypdf import PdfReader
    chunks = []
    
    # Extract basic text
    reader = PdfReader(str(file_path))
    for i, page in enumerate(reader.pages):
        txt = page.extract_text() or ""
        for line in txt.splitlines():
            line = line.strip()
            if not line: 
                continue
            chunks.append({"text": line, "anchor": Anchor(kind="page", value=i+1)})
    
    # Extract tables (if pdfplumber is available)
    try:
        from ..parsers.table_extractor import extract_tables_from_pdf, table_to_requirement_text
        
        tables = extract_tables_from_pdf(file_path)
        print(f"📊 Extracted {len(tables)} tables from PDF")
        
        for table in tables:
            # Add table as a special chunk with markdown representation
            table_text = table_to_requirement_text(table)
            chunks.append({
                "text": table_text,
                "anchor": Anchor(kind="page", value=table["page"]),
                "is_table": True,
                "table_data": table
            })
    except Exception as e:
        print(f"⚠️  Table extraction failed: {e}")
    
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

EXTRACTOR_REGISTRY = {
    ".pdf": ("pdf", extract_pdf),
    ".docx": ("docx", extract_docx),
    ".txt": ("txt", lambda p: extract_plaintext(p, "line")),
    ".md": ("markdown", lambda p: extract_plaintext(p, "line")),
}

def get_extractor(file_suffix: str):
    entry = EXTRACTOR_REGISTRY.get(file_suffix.lower())
    if entry:
        return entry
    raise HTTPException(
        status_code=400, 
        detail=f"Unsupported file type '{file_suffix}'. Provide one of {', '.join(EXTRACTOR_REGISTRY.keys())}."
    )

# -------- LLM Logic --------
async def _discover_id_pattern_with_llm(sample_text: str) -> tuple[str | None, re.Pattern | None]:
    prompt = f"""You are analyzing a requirements document to identify the ID naming pattern used.

SAMPLE TEXT FROM DOCUMENT:
{sample_text[:3000]}

TASK: Identify the requirement ID pattern used in this document.

Common patterns include:
- REQ-001, REQ-002 (prefix + number)
- SRS-1.2.3 (prefix + dotted number)
- FR_001, NFR_002 (prefix_number with underscores)
- US-123, STORY-456 (user story format)
- 3.1.1, 4.2.1 (section numbers as IDs)
- FUNC-REQ-001 (multi-part prefix)

Analyze the text and return ONLY a JSON object.

EXAMPLE INPUT:
Text: "REQ-001: System shall boot."
JSON Output:
{{
  "pattern_found": true,
  "pattern_description": "REQ-001 style",
  "example_ids": ["REQ-001"],
  "regex": "(REQ-\\\\d+)"
}}

YOUR TASK:
Return ONLY the JSON object for the text above. Do not include any explanations or markdown formatting.

{{
  "pattern_found": true/false,
  "pattern_description": "Brief description of the pattern",
  "example_ids": ["ID1", "ID2", "ID3"],
  "regex": "Python regex pattern with ONE capture group around the ID"
}}

IMPORTANT for regex:
- Use \\b for word boundaries where appropriate.
- **CRITICAL**: Use a SINGLE capturing group `(...)` around the ENTIRE ID.
- Use NON-capturing groups `(?:...)` for internal sets (like repeated digits).
- Example for "3.1.1": `((?:\\d+\\.)+\\d+)`  <-- Correct (One outer capture)
- Example for "3.1.1": `(\\d+\\.)+\\d+`      <-- WRONG (Captures only last digit)

Return ONLY the JSON object:"""

    try:
        from app.llm_client import get_llm_client
        llm = get_llm_client()
        
        result = await llm.generate(prompt, stream=False)
        response_text = result.get("response", "")
        
        # Strip Markdown code fences if present
        clean_text = re.sub(r"```json\s*|\s*```", "", response_text).strip()
        print(f"🛠️ [LLM Discovery] Raw Response: {clean_text[:500]}...") # Log it!
        
        match = re.search(r'\{.*\}', clean_text, re.DOTALL)
        found_llm_pattern = False
        
        if match:
            try:
                result = json.loads(match.group(0))
                if result.get("pattern_found") and result.get("regex"):
                    regex_str = result.get("regex")
                    print(f"🛠️ [LLM Discovery] Strategy Proposed: {result.get('pattern_description')} -> Regex: {regex_str}")
                    try:
                        compiled = re.compile(regex_str, re.IGNORECASE)
                        return result.get("pattern_description"), compiled
                    except re.error as e:
                        print(f"⚠️ [LLM Discovery] Invalid regex: {e}")
            except json.JSONDecodeError:
                print(f"⚠️ [LLM Discovery] JSON parse failed.")
        
        # --- FALLBACK HEURISTICS ---
        # If LLM failed, let's try strict Section ID detection (common in specs)
        # Pattern: Start of line, Digits.Digits.Digits (at least one dot), then space
        print("🛠️ [LLM Discovery] LLM failed to find pattern. Trying hardcoded fallback: Section IDs.")
        
        section_regex = re.compile(r"(?:^|\s)((?:\d+\.)+\d+)", re.MULTILINE)
        # Quick check if this pattern actually exists in sample
        if len(section_regex.findall(sample_text)) > 3:
            print("✅ [LLM Discovery] Fallback: Detected Section ID pattern (e.g., 3.1.1).")
            return "Section IDs (Fallback)", section_regex
                
    except Exception as e:
        print(f"⚠️  LLM pattern discovery failed: {e}")
    
    return None, None



def extract_all_configured_ids(text: str, patterns: List[re.Pattern]) -> List[tuple[int, str]]:
    """
    Find all configured IDs in text.
    Returns list of (start_index, req_id), sorted by position.
    """
    matches = []
    # print(f"[DEBUG] Scanning chunk of len {len(text)} with {len(patterns)} patterns") 
    for rx in patterns:
        # print(f"[DEBUG] Pattern: {rx.pattern}")
        for m in rx.finditer(text):
            req_id = m.group(1).strip()
            # print(f"[DEBUG] Found ID {req_id} at {m.start()}")
            matches.append((m.start(), req_id))
    
    # Sort by position
    matches.sort(key=lambda x: x[0])
    return matches

def extract_configured_id(line: str, patterns: List[re.Pattern]) -> str | None:
    # Use the new multi-extractor to find the first one
    all_ids = extract_all_configured_ids(line, patterns)
    return all_ids[0][1] if all_ids else None




async def _detect_requirements_llm(chunks: List[dict], regex_found_ids: set) -> List[dict]:
    results = []
    auto_id_counter = 1
    
    unmatched_chunks = []
    for chunk in chunks:
        text = chunk["text"]
        if len(text) < 20 or any(rid in text for rid in regex_found_ids):
            continue
        unmatched_chunks.append(chunk)
    
    if not unmatched_chunks:
        return results
    
    print(f"🤖 LLM EXTRACTION: Analyzing {len(unmatched_chunks)} unmatched chunks...")
    
    batch_size = 5
    for i in range(0, len(unmatched_chunks), batch_size):
        batch = unmatched_chunks[i:i + batch_size]
        
        prompt_parts = [
            "You are a requirements engineer. Extract requirements from the following text chunks.",
            "A requirement typically:",
            "- Describes what the system SHOULD do or MUST provide",
            "- Contains verbs like 'provide', 'support', 'allow', 'enable', 'ensure'",
            "- Specifies functionality, constraints, or quality attributes",
            "",
            "For each chunk, if it contains a requirement (even implicit), extract it.",
            "Return ONLY a JSON array. Each item: {\"id\": \"AUTO-XXX\", \"text\": \"...\", \"priority\": \"must/should/may\"}",
            "If a chunk contains NO requirement, omit it from the array.",
            "",
            "TEXT CHUNKS:"
        ]
        
        for j, chunk in enumerate(batch):
            prompt_parts.append(f"[{j}] {chunk['text']}")
        
        prompt_parts.append("")
        prompt_parts.append("Return ONLY valid JSON array:")
        
        prompt = "\n".join(prompt_parts)
        
        try:
            from app.llm_client import get_llm_client
            llm = get_llm_client()
            
            result = await llm.generate(prompt, stream=False)
            response_text = result.get("response", "")
            
            # Parse JSON
            import re, json
            match = re.search(r'\[.*\]', response_text, re.DOTALL)
            if match:
                extracted = json.loads(match.group(0))
                if isinstance(extracted, list):
                    for item in extracted:
                        req_id = item.get("id", f"AUTO-{auto_id_counter:04d}")
                        text = item.get("text", "").strip()
                        priority = item.get("priority", "unspecified").lower()
                        
                        if text and len(text) >= 10:
                            anchor = batch[0]["anchor"]
                            for chunk in batch:
                                if text[:30] in chunk["text"]:
                                    anchor = chunk["anchor"]
                                    break
                            
                            results.append({
                                "id": req_id,
                                "title": req_id,
                                "text": text,
                                "anchors": [anchor],
                                "priority": priority if priority in ["must", "should", "may"] else "unspecified",
                                "llm_extracted": True
                            })
                            auto_id_counter += 1
        except Exception as e:
            print(f"⚠️  LLM extraction failed for batch {i//batch_size + 1}: {e}")
    
    print(f"✅ LLM EXTRACTION: Found {len(results)} additional requirements")
    return results

async def detect_requirements(chunks, use_llm: bool = False):
    """
    Smart requirement detection with auto-fallback to LLM discovery.
    
    Strategy:
    1. Try regex patterns from id_patterns.yaml first (fast, free)
    2. If regex finds 0 requirements, automatically try LLM pattern discovery
    3. Re-run regex with discovered pattern
    4. Optionally use LLM extraction for implicit requirements (if use_llm=True)
    """
    llm_discovered_patterns = []
    
    # Step 1: Try configured regex patterns first
    print(f"🔍 Trying regex patterns from id_patterns.yaml...")
    reqs = _detect_requirements_regex(chunks, extra_patterns=[])
    print(f"📊 REGEX found {len(reqs)} requirements")
    
    # Step 2: Smart auto-detection - if regex found nothing, try LLM discovery
    if len(reqs) == 0 and chunks:
        print(f"⚠️  Regex found 0 requirements. Enabling LLM pattern discovery as fallback...")
        sample_text = "\n\n".join([c["text"] for c in chunks[:15]])
        pattern_desc, llm_pattern = await _discover_id_pattern_with_llm(sample_text)
        
        if llm_pattern:
            print(f"✅ LLM discovered pattern: {pattern_desc}")
            llm_discovered_patterns.append(llm_pattern)
            
            # Re-run regex with discovered pattern
            reqs = _detect_requirements_regex(chunks, extra_patterns=llm_discovered_patterns)
            print(f"📊 REGEX (with LLM pattern) found {len(reqs)} requirements")
    
    # Step 3: Optional LLM extraction for implicit requirements
    regex_found_ids = {r["id"] for r in reqs}
    
    if use_llm:
        llm_reqs = await _detect_requirements_llm(chunks, regex_found_ids)
        reqs.extend(llm_reqs)
        print(f"📊 TOTAL (with LLM extraction) found {len(reqs)} requirements")
    
    # Deduplication
    seen_ids = set()
    unique_reqs = []
    for r in reqs:
        if r["id"] not in seen_ids:
            seen_ids.add(r["id"])
            unique_reqs.append(r)
    reqs = unique_reqs
    
    # Classification (with LLM fallback)
    lexicon_path = Path(config.storage_dir) / config.lexicon_file
    if not lexicon_path.exists():
        # Fallback to assets directory, as for the ID patterns
        lexicon_path = Path(__file__).parent.parent.parent.parent / "assets" / config.lexicon_file
    lexicon = load_type_lexicon(lexicon_path)
    
    # Use LLM classification if lexicon is empty or unavailable
    use_llm_classification = not lexicon or len(lexicon) == 0
    
    if use_llm_classification:
        print("🤖 Using LLM-based classification (domain-agnostic)...")
        for r in reqs:
            primary, labels = await _llm_classify_requirement(r["text"])
            r["rtype_primary"] = primary
            r["rtypes"] = labels
    else:
        print(f"📚 Using keyword-based classification with {len(lexicon)} categories...")
        for r in reqs:
            primary, labels = classify_types(r["text"], lexicon)
            r["rtype_primary"] = primary
            r["rtypes"] = labels
    
    return reqs

# -------- BACKGROUND TASK --------
async def run_background_ingestion(file_path: Path, conversation_id: UUID, file_name: str, size_bytes: int, file_hash: str):
    """
    Background Task: Encapsulate all heavy ingestion logic.
    Manages its own DB session via get_db_context().
    """
    start_time = time.time()
    print(f"🏁 BACKGROUND TASK STARTED for {file_name}")
    
    async with get_db_context() as db:
        try:
            # Re-fetch conversation to update status later
            result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
            conversation = result.scalar_one_or_none()
            if not conversation:
                print(f"❌ Conversation {conversation_id} not found in background task!")
                return
            
            # 1. Extract Text
            suffix = Path(file_name).suffix.lower()
            parser_name, extractor = get_extractor(suffix)
            
            # This is CPU heavy
            chunks = normalize_chunks(extractor(file_path))
            chunk_count = len(chunks)
            print(f"🔍 Extracted {chunk_count} chunks")
            
            # 2. Create Document record
            document = Document(
                conversation_id=conversation_id,
                file_name=file_name,
                file_size_bytes=size_bytes,
                file_hash=file_hash,
                parser_type=parser_name,
                chunk_count=chunk_count,
                meta={}
            )
            db.add(document)
            await db.flush()
            await db.refresh(document)
            
            if chunk_count == 0:
                print("⚠️ No chunks found, aborting ingestion.")
                # Mark as ready but with error? Or just ready=True and no reqs.
                conversation.ready = True
                await db.commit()
                return

            # 3. Detect Requirements
            print("Running requirement detection...")
            # Smart detection: tries regex first, auto-enables LLM pattern discovery if needed
            reqs = await detect_requirements(chunks, use_llm=False)
            print(f"✅ Detected {len(reqs)} requirements")
            
            # 4. Save Requirements
            req_models = []
            db_reqs = []
            for r in reqs:
                db_req = DBRequirement(
                    conversation_id=conversation_id,
                    document_id=document.id,
                    req_id=r["id"],
                    title=r.get("title"),
                    text=r["text"],
                    rtype_primary=r.get("rtype_primary", "other"),
                    rtypes=r.get("rtypes", []),
                    priority=r.get("priority", "unspecified"),
                    anchors=[a.model_dump() for a in r["anchors"]] if r.get("anchors") else [],
                    meta={}
                )
                db.add(db_req)
                db_reqs.append(db_req)
            
            await db.flush()
            for db_req in db_reqs:
                await db.refresh(db_req)
            
            # 5. Generate Embeddings
            print("generating embeddings...")
            from app.llm_client import get_llm_client
            llm = get_llm_client()
            
            for db_req in db_reqs:
                try:
                    result = await llm.embed(db_req.text)
                    embedding_vector = result.get("embedding")
                    if embedding_vector:
                        db_emb = DBEmbedding(
                            conversation_id=conversation_id,
                            requirement_id=db_req.id,
                            model_name=config.embed_model,
                            embedding=embedding_vector
                        )
                        db.add(db_emb)
                except Exception as e:
                    print(f"⚠️ Embedding failed for {db_req.req_id}: {e}")
            
            # 6. Create Run Record & Mark Ready
            elapsed = round(time.time() - start_time, 3)
            ingestion_run = IngestionRun(
                conversation_id=conversation_id,
                document_id=document.id,
                requirements_extracted=len(db_reqs),  # SOLUTION C: Fixed - use db_reqs not req_models
                elapsed_sec=elapsed,
                status="success",
                meta={"parser": parser_name, "file_hash": file_hash}
            )
            db.add(ingestion_run)
            
            conversation.ready = True
            await db.commit()
            print(f"✅ BACKGROUND TASK COMPLETE. Conversation {conversation_id} is READY.")
            
        except Exception as e:
            print(f"❌ BACKGROUND TASK ERROR: {e}")
            import traceback
            traceback.print_exc()
            # Record the failure and mark the conversation ready, so the UI stops waiting
            await db.rollback()
            result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
            conversation = result.scalar_one_or_none()
            if conversation:
                conversation.ready = True
                db.add(IngestionRun(
                    conversation_id=conversation_id,
                    status="failed",
                    error_message=str(e)[:500],
                    meta={"file_name": file_name, "file_hash": file_hash}
                ))
                await db.commit()
        finally:
            try:
                file_path.unlink()
            except:
                pass

# -------- API endpoint --------
@router.post("", response_model=IngestResult, status_code=202)
async def ingest(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """
    Ingest a PDF/DOCX file asynchronously.
    Returns 202 Accepted immediately.
    """
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="Uploaded file is missing a filename.")
        # Reject unsupported types now: the background task cannot answer the user
        get_extractor(Path(file.filename).suffix)

        # Get or create conversation (Synchronous DB part)
        user_id = UUID(user["user_id"])
        conversation = None
        
        if x_conversation_id:
            result = await db.execute(
                select(Conversation).where(
                    Conversation.id == UUID(x_conversation_id),
                    Conversation.user_id == user_id
                )
            )
            conversation = result.scalar_one_or_none()
        
        if not conversation:
            # Derive title from filename (strip extension)
            import re
            title = re.sub(r'\.[^/.]+$', '', file.filename or "").strip() or "Conversation"
            conversation = Conversation(user_id=user_id, title=title, ready=False)
            db.add(conversation)
            await db.commit()
            await db.refresh(conversation)
        else:
            # Reset ready status
            conversation.ready = False
            await db.commit()

        # Save file to generic temp location
        tmp_dir = Path(config.storage_dir) / "ingest_temp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        # Unique filename to avoid collisions
        safe_name = f"{uuid.uuid4()}{Path(file.filename).suffix.lower()}"
        saved_path = tmp_dir / safe_name
        
        hasher = hashlib.sha256()
        size_bytes = 0
        with saved_path.open("wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size_bytes += len(chunk)
                f.write(chunk)
                hasher.update(chunk)
        file_hash = hasher.hexdigest()

        # Queue background task
        background_tasks.add_task(
            run_background_ingestion,
            file_path=saved_path,
            conversation_id=conversation.id,
            file_name=file.filename,
            size_bytes=size_bytes,
            file_hash=file_hash
        )

        return IngestResult(
            message="Ingestion started in background",
            conversation_id=str(conversation.id),
            status="processing"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Ingestion Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

