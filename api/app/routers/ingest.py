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
import os, re, json, hashlib, time
import yaml
import httpx
import shutil

from ..config import config
from ..database import get_db, get_db_context
from ..auth import get_current_user
from ..dependencies import get_or_create_conversation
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
    llm_discovered_patterns = []
    
    if use_llm and chunks:
        sample_text = "\n\n".join([c["text"] for c in chunks[:15]])
        print(f"🔍 Running LLM pattern discovery on sample text...")
        pattern_desc, llm_pattern = await _discover_id_pattern_with_llm(sample_text)
        if llm_pattern:
            print(f"✅ LLM discovered pattern: {pattern_desc}")
            llm_discovered_patterns.append(llm_pattern)
    
    reqs = _detect_requirements_regex(chunks, extra_patterns=llm_discovered_patterns)
    regex_found_ids = {r["id"] for r in reqs}
    
    print(f"📊 REGEX found {len(reqs)} requirements")
    
    if use_llm:
        llm_reqs = await _detect_requirements_llm(chunks, regex_found_ids)
        reqs.extend(llm_reqs)
        print(f"📊 TOTAL found {len(reqs)} requirements")
    
    # Deduplication
    seen_ids = set()
    unique_reqs = []
    for r in reqs:
        if r["id"] not in seen_ids:
            seen_ids.add(r["id"])
            unique_reqs.append(r)
    reqs = unique_reqs
    
    # Classification
    lexicon_path = Path(config.storage_dir) / config.lexicon_file
    lexicon = load_type_lexicon(lexicon_path)
    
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
            reqs = await detect_requirements(chunks, use_llm=True)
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
            # Try to mark conversation as ready (so UI doesn't spin forever) but maybe with error?
            # Or leave it as not ready? 
            # Ideally we'd have a 'failed' status on conversation, but 'ready' is boolean.
            # Let's clean up temp file anyway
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
            conversation = Conversation(user_id=user_id, title="New Conversation", ready=False)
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
        safe_name = f"{uuid.uuid4()}_{file.filename}" if 'uuid' in locals() else f"{int(time.time())}_{file.filename}"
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

