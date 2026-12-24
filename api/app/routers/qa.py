# api/app/routers/qa.py
"""
Database-backed QA router with pgvector similarity search and chat history storage.
"""
from fastapi import APIRouter, Depends, HTTPException, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text, func
import numpy as np
import sys
import json

from ..database import get_db
from ..auth import get_current_user
from ..models import Conversation, Requirement, Embedding
from ..llm_client import get_llm_client
from uuid import UUID

router = APIRouter(prefix="/qa", tags=["qa"])

# MATERIALIZED makes PostgreSQL compare every requirement of the conversation. Without it, a
# large conversation uses the approximate index, which looks at about 40 rows and then
# filters them: most of the results asked for are missing.
VECTOR_SEARCH = text("""
    WITH mine AS MATERIALIZED (
        SELECT requirement_id, embedding FROM embeddings WHERE conversation_id = :conv_id
    )
    SELECT r.id, r.req_id, r.text, r.rtype_primary, r.priority,
           1 - (mine.embedding <=> CAST(:embedding AS vector)) AS similarity
    FROM mine
    JOIN requirements r ON r.id = mine.requirement_id
    ORDER BY mine.embedding <=> CAST(:embedding AS vector)
    LIMIT :top_k
""")

class ChatTurn(BaseModel):
    role: str
    content: str

class QAQuery(BaseModel):
    query: str
    top_k: int = 100
    use_llm: bool = True
    use_reranking: bool = True  # Enable LLM-as-a-Judge re-ranking
    min_confidence: float = 0.0
    history: Optional[List[ChatTurn]] = None

class QAResponse(BaseModel):
    answer: str
    citations: List[dict]
    confidence: float

def _normalize_vector(v: np.ndarray) -> np.ndarray:
    """L2-normalize a vector."""
    norm = np.linalg.norm(v)
    return v / norm if norm > 0 else v


def _snippet(text: str, max_len: int = 200) -> str:
    """Generate snippet from text."""
    t = " ".join(text.split())
    return t if len(t) <= max_len else t[:max_len - 3] + "..."


def _cosine_to_confidence(similarity: float) -> float:
    """
    Map cosine similarity [-1, 1] to confidence [0, 1].
    Calibrated so that similarity >= 0.7 maps to "high confidence" (>= 0.85).
    """
    # Linear mapping: (sim + 1) / 2 gives [0, 1] range
    # Apply a gentle curve to boost mid-range values
    raw = (similarity + 1.0) / 2.0
    boosted = raw ** 0.7 if raw > 0 else 0.0
    return float(min(1.0, boosted))


def _confidence_label(conf: float) -> str:
    """Map numeric confidence to human-readable label."""
    if conf >= 0.85:
        return "high"
    elif conf >= 0.65:
        return "medium"
    else:
        return "low"


async def _llm_rerank(query: str, candidates: List[dict]) -> List[dict]:
    """
    LLM-as-a-Judge: Ask the LLM to score each candidate's relevance to the query.
    Returns candidates with updated 'rerank_score' field, sorted by relevance.
    """
    if not candidates:
        return candidates
    
    # Build a simple scoring prompt
    prompt_parts = [
        "You are a relevance judge. Score how well each requirement answers the query.",
        "Return ONLY a JSON array of scores from 0.0 to 1.0, one per requirement, in order.",
        "1.0 = perfectly answers the query, 0.0 = completely irrelevant.",
        "",
        f"QUERY: {query}",
        "",
        "REQUIREMENTS:"
    ]
    
    for i, c in enumerate(candidates):
        req_id = c.get("req_id", f"REQ-{i}")
        text = c.get("text", "")[:500]  # Truncate for speed
        prompt_parts.append(f"[{i}] {req_id}: {text}")
    
    prompt_parts.append("")
    prompt_parts.append("Return ONLY a JSON array like [0.8, 0.5, 0.9, ...] with no explanation.")
    
    prompt = "\n".join(prompt_parts)
    
    try:
        llm = get_llm_client()
        result = await llm.generate(prompt, stream=False)
        response_text = result.get("response", "")
        
        # Parse JSON array from response
        import re
        match = re.search(r'\[([\d.,\s]+)\]', response_text)
        if match:
            scores = [float(s.strip()) for s in match.group(1).split(",")]
            # Apply scores to candidates
            for i, c in enumerate(candidates):
                if i < len(scores):
                    c["rerank_score"] = max(0.0, min(1.0, scores[i]))
                else:
                    c["rerank_score"] = c.get("confidence", 0.5)
        else:
            # Fallback: keep original confidence
            for c in candidates:
                c["rerank_score"] = c.get("confidence", 0.5)
    except Exception as e:
        print(f"⚠️ Rerank failed: {e}")
        # On any error, use original confidence as rerank score
        for c in candidates:
            c["rerank_score"] = c.get("confidence", 0.5)
    
    # Sort by rerank_score descending
    candidates.sort(key=lambda x: x.get("rerank_score", 0), reverse=True)
    return candidates


async def _embed_query(query: str) -> List[float]:
    """Embed query text via LLM Client."""
    llm = get_llm_client()
    result = await llm.embed(query[:1000])
    ej = result.get("embedding")
    
    if not ej:
        raise RuntimeError(f"Embedding error: {result}")
    
    embedding = np.array(ej, dtype="float32")
    normalized = _normalize_vector(embedding)
    return normalized.tolist()


@router.get("/requirements")
async def get_requirements(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """
    Get all requirements for a conversation.
    Used to populate dropdowns for manual test creation.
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
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Fetch all requirements for this conversation
    result = await db.execute(
        select(Requirement)
        .where(Requirement.conversation_id == conv_id)
        .order_by(Requirement.req_id)
    )
    requirements = result.scalars().all()
    
    # Return simplified list
    return [
        {
            "id": str(req.id),
            "req_id": req.req_id,
            "text": req.text,
            "priority": req.priority,
        }
        for req in requirements
    ]


@router.post("", response_class=StreamingResponse)
async def qa(
    body: QAQuery,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """
    Answer questions using pgvector similarity search and LLM generation.
    Returns a Server-Sent Events (SSE) stream.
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
    
    
    # Try vector similarity search first
    print(f"🔍 DEBUG QA: Query = '{body.query}'")
    sys.stdout.flush()
    
    matches = []
    search_method = "none"
    
    # Check if embeddings exist for this conversation
    embed_count = await db.scalar(
        select(func.count()).select_from(Embedding).where(Embedding.conversation_id == conv_id)
    )
    
    print(f"🔍 DEBUG QA: Found {embed_count} embeddings in database")
    sys.stdout.flush()
    
    if embed_count > 0:
        # Use vector search
        print(f"🔍 DEBUG QA: Using VECTOR SEARCH...")
        sys.stdout.flush()
        
        query_embedding = await _embed_query(body.query)
        
        # Convert to PostgreSQL array format for parameterized query
        embedding_str = "[" + ",".join(map(str, query_embedding)) + "]"
        
        # Retrieve more candidates for re-ranking
        retrieve_k = body.top_k * 2 if body.use_reranking else body.top_k
        
        result = await db.execute(
            VECTOR_SEARCH, 
            {
                "conv_id": str(conv_id), 
                "top_k": retrieve_k,
                "embedding": embedding_str
            }
        )
        matches = result.fetchall()
        search_method = "vector"
    else:
        # Fall back to full-text search
        print(f"🔍 DEBUG QA: No embeddings found, using FULL-TEXT SEARCH...")
        sys.stdout.flush()
        
        # Simple text search on requirements
        search_terms = body.query.lower().split()[:5]  # Use first 5 words
        
        from sqlalchemy import or_
        
        # Build text search conditions
        conditions = []
        for term in search_terms:
            if len(term) > 2:  # Skip very short words
                conditions.append(Requirement.text.ilike(f"%{term}%"))
        
        if conditions:
            result = await db.execute(
                select(Requirement)
                .where(
                    Requirement.conversation_id == conv_id,
                    or_(*conditions)
                )
                .limit(body.top_k)
            )
            reqs = result.scalars().all()
            
            # Convert to match format
            matches = [type('obj', (object,), {
                'req_id': r.req_id,
                'text': r.text,
                'rtype_primary': r.rtype_primary,
                'priority': r.priority,
                'similarity': 0.5  # Default similarity for text search
            })() for r in reqs]
            
            search_method = "text"
        else:
            # No valid search terms, return all requirements
            result = await db.execute(
                select(Requirement)
                .where(Requirement.conversation_id == conv_id)
                .limit(body.top_k)
            )
            reqs = result.scalars().all()
            matches = [type('obj', (object,), {
                'req_id': r.req_id,
                'text': r.text,
                'rtype_primary': r.rtype_primary,
                'priority': r.priority,
                'similarity': 0.3
            })() for r in reqs]
            search_method = "all"
    
    print(f"🔍 DEBUG QA: Found {len(matches)} matches using {search_method} search")
    sys.stdout.flush()

    citations = []
    confidence = 0.0
    
    if matches:
        # Build ranked list with calibrated confidence
        ranked = []
        for m in matches:
            sim = float(getattr(m, 'similarity', 0.0))
            conf = round(_cosine_to_confidence(sim), 3)
            
            # Skip if below min confidence
            if conf < body.min_confidence:
                continue
                
            ranked.append({
                "req_id": m.req_id,
                "text": m.text,
                "rtype_primary": m.rtype_primary,
                "priority": m.priority,
                "similarity": sim,
                "confidence": conf,
                "confidence_label": _confidence_label(conf),
            })
        
        # Sort by confidence desc
        ranked.sort(key=lambda x: x["confidence"], reverse=True)
        
        # LLM-as-a-Judge Re-ranking
        if body.use_reranking and body.use_llm and ranked and search_method == "vector":
            print(f"🔍 DEBUG QA: Starting LLM re-ranking for {len(ranked)} candidates...")
            
            ranked = await _llm_rerank(body.query, ranked)
            
            # Update confidence
            for r in ranked:
                rerank = r.get("rerank_score", r["confidence"])
                blended = 0.7 * rerank + 0.3 * r["confidence"]
                r["confidence"] = round(blended, 3)
                r["confidence_label"] = _confidence_label(blended)
            
            # Re-sort after blending
            ranked.sort(key=lambda x: x["confidence"], reverse=True)
            print(f"✅ DEBUG QA: Re-ranking complete. Top confidence: {ranked[0]['confidence']:.3f}")
        
        # Trim to top_k
        ranked = ranked[:body.top_k]
        
        # Build citations
        citations = [
            {
                "rank": i + 1,
                "req_id": r["req_id"],
                "snippet": _snippet(r["text"]),
                "similarity": round(r["similarity"], 3),
                "confidence": r["confidence"],
                "confidence_label": r["confidence_label"],
                "rtype": r["rtype_primary"],
            }
            for i, r in enumerate(ranked)
        ]
        
        confidence = ranked[0]["confidence"] if ranked else 0.0

    # Prepare for streaming
    async def event_generator():
        answer_accumulator = ""
        
        # 1. Send metadata event (citations) first
        yield f"data: {json.dumps({'type': 'citations', 'citations': citations, 'confidence': confidence})}\n\n"
        
        if not body.use_llm or not matches:
             # If no LLM needed or no matches, we are done
             yield f"data: {json.dumps({'type': 'done'})}\n\n"
             return

        # 2. Build Prompt
        context = "\n\n".join([
            f"[{r['req_id']}] (Type: {r['rtype_primary']}, Priority: {r['priority']})\n{r['text']}"
            for r in ranked
        ])
        
        history_block = ""
        if body.history:
            formatted = []
            for turn in body.history[-10:]:
                role = (turn.role or "user").strip().lower()
                label = "USER" if role == "user" else "ASSISTANT"
                formatted.append(f"{label}: {turn.content.strip()}")
            if formatted:
                history_block = "Previous conversation:\n" + "\n".join(formatted) + "\n\n"
        
        prompt = (
            "You are an expert assistant answering questions about a requirements document. "
            "Use ONLY the context below; do not invent facts.\n\n"
            f"{history_block}"
            f"CONTEXT (retrieved requirements):\n{context}\n\n"
            f"QUESTION: {body.query}\n\n"
            "INSTRUCTIONS:\n"
            "1. First, briefly assess if the context contains information to answer the question.\n"
            "2. If the context fully answers the question, provide a confident answer starting with 'Based on the requirements...'.\n"
            "3. If the context is partially relevant, state 'The available requirements provide partial information...' then give your best answer.\n"
            "4. If the context does not contain relevant information, clearly state 'The retrieved requirements do not contain information about this topic.'\n"
            "5. Always cite requirement IDs (e.g., [REQ-001]) inline when referencing specific requirements.\n\n"
            "Answer:"
        )

        # 3. Stream from LLM
        try:
            llm = get_llm_client()
            
            # The client abstraction returns an AsyncGenerator when stream=True
            response_generator = await llm.generate(prompt, stream=True)
            
            async for token in response_generator:
                if token:
                    answer_accumulator += token
                    # Send text chunk event (SSE format)
                    yield f"data: {json.dumps({'type': 'chunk', 'token': token})}\n\n"
                        
        except Exception as e:
            print(f"❌ Streaming error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"
            return
        
        # 4. Save to DB (after streaming is complete)
        try:
            # We must re-instantiate models if connection was closed or just use the IDs
            
            # Store chat message
            from ..models import ChatMessage
            
            user_msg = ChatMessage(
                conversation_id=conv_id,
                role="user",
                content=body.query,
                meta={}
            )
            db.add(user_msg)
            
            assistant_msg = ChatMessage(
                conversation_id=conv_id,
                role="assistant",
                content=answer_accumulator,
                citations=citations,
                meta={"confidence": confidence}
            )
            db.add(assistant_msg)
            await db.commit()
            print("✅ Chat history saved.")
            
        except Exception as e:
             print(f"⚠️ Failed to save chat history: {e}")
        
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

