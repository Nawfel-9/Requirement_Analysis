# api/app/routers/index_db.py
"""
Database-backed version of index router.
Replaces FAISS file storage with PostgreSQL pgvector.
"""
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
import numpy as np
import httpx
import time

from ..config import config
from ..database import get_db
from ..auth import get_current_user
from ..models import Conversation, Requirement, Embedding
from uuid import UUID

router = APIRouter(prefix="/index", tags=["index"])

class IndexRequest(BaseModel):
    mode: str = "rebuild"          # "rebuild" | "append"
    dedupe_by: str = "id"          # "id" | "embedding_exists"

class IndexResult(BaseModel):
    total_indexed: int
    embeddings_created: int
    mode: str
    elapsed_sec: float

def _normalize(mat: np.ndarray) -> np.ndarray:
    """L2-normalize each row for cosine similarity."""
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1, norms)
    return mat / norms

async def _embed_text(text: str, model: str) -> List[float]:
    """Embed a single text via LLM client."""
    from app.llm_client import get_llm_client
    llm = get_llm_client()
    
    result = await llm.embed(text[:1000])
    embedding_vector = result.get("embedding")
    
    if not embedding_vector:
        raise RuntimeError(f"Embedding generation failed")
    
    # Normalize for cosine similarity
    embedding = np.array(embedding_vector, dtype="float32")
    normalized = _normalize(embedding.reshape(1, -1))[0]
    return normalized.tolist()

@router.post("", response_model=IndexResult)
async def build_index(
    body: IndexRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    x_conversation_id: Optional[str] = Header(None),
):
    """
    Build or update embeddings index for requirements.
    Uses pgvector for storage instead of FAISS.
    """
    import sys
    
    print(f"🚀 DEBUG INDEX: Endpoint called with mode={body.mode}, conv_id={x_conversation_id}")
    sys.stdout.flush()
    
    try:
        t0 = time.time()
        
        # Get conversation
        if not x_conversation_id:
            raise HTTPException(status_code=400, detail="x-conversation-id header required")
        
        user_id = UUID(user["user_id"])
        conv_id = UUID(x_conversation_id)
        
        print(f"🔍 DEBUG INDEX: user_id={user_id}, conv_id={conv_id}")
        sys.stdout.flush()
        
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
        
        # Load requirements for this conversation
        result = await db.execute(
            select(Requirement).where(Requirement.conversation_id == conv_id)
        )
        requirements = result.scalars().all()
        
        print(f"🔍 DEBUG INDEX: Found {len(requirements)} requirements")
        sys.stdout.flush()
        
        if not requirements:
            return IndexResult(
                total_indexed=0,
                embeddings_created=0,
                mode=body.mode,
                elapsed_sec=round(time.time() - t0, 3)
            )
        
        # Determine which requirements need embedding
        to_embed = []
        
        if body.mode == "rebuild":
            # Delete existing embeddings using SQLAlchemy (prevents SQL injection)
            from sqlalchemy import delete
            await db.execute(
                delete(Embedding).where(Embedding.conversation_id == conv_id)
            )
            to_embed = requirements
        else:  # append mode
            # Only embed requirements that don't have embeddings yet
            for req in requirements:
                result = await db.execute(
                    select(Embedding).where(
                        Embedding.requirement_id == req.id,
                        Embedding.model_name == config.embed_model
                    )
                )
                existing = result.scalar_one_or_none()
                if not existing:
                    to_embed.append(req)
        
        
        # Create embeddings
        embeddings_created = 0
        print(f"🔍 DEBUG INDEX: Creating embeddings for {len(to_embed)} requirements...")
        sys.stdout.flush()
        
        for i, req in enumerate(to_embed, 1):
            try:
                # Generate embedding
                print(f"  Embedding {i}/{len(to_embed)}: {req.req_id[:30]}...")
                sys.stdout.flush()
                embedding_vector = await _embed_text(req.text, config.embed_model)
                print(f"  ✅ Generated {len(embedding_vector)}-dim vector")
                sys.stdout.flush()
                
                # Store in database
                embedding = Embedding(
                    conversation_id=conv_id,
                    requirement_id=req.id,
                    model_name=config.embed_model,
                    embedding=embedding_vector
                )
                db.add(embedding)
                embeddings_created += 1
            except Exception as e:
                print(f"  ❌ Failed to embed {req.req_id}: {e}")
                sys.stdout.flush()
        
        await db.commit()
        print(f"✅ DEBUG INDEX: Committed {embeddings_created} embeddings to database")
        sys.stdout.flush()
        
        return IndexResult(
            total_indexed=len(requirements),
            embeddings_created=embeddings_created,
            mode=body.mode,
            elapsed_sec=round(time.time() - t0, 3)
        )
    
    except Exception as e:
        print(f"❌ DEBUG INDEX ERROR: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        raise
