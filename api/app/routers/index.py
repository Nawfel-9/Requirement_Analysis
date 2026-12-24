"""Prepares again the search by meaning, for example after a failure or a change of model."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..dependencies import current_conversation
from ..embeddings import add_embeddings
from ..models import Conversation, Embedding, Requirement

router = APIRouter(prefix="/index", tags=["index"])


class IndexRequest(BaseModel):
    mode: Literal["rebuild", "append"] = "rebuild"  # append only adds what is missing


class IndexResult(BaseModel):
    total_indexed: int
    embeddings_created: int


@router.post("")
async def build_index(
    body: IndexRequest,
    conversation: Conversation = Depends(current_conversation),
    db: AsyncSession = Depends(get_db),
) -> IndexResult:
    if body.mode == "rebuild":
        await db.execute(delete(Embedding).where(Embedding.conversation_id == conversation.id))
    requirements = (await db.scalars(select(Requirement).where(Requirement.conversation_id == conversation.id))).all()
    known = set(await db.scalars(select(Embedding.requirement_id).where(Embedding.conversation_id == conversation.id)))
    missing = [requirement for requirement in requirements if requirement.id not in known]
    await add_embeddings(db, missing)
    await db.commit()
    return IndexResult(total_indexed=len(requirements), embeddings_created=len(missing))
