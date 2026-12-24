"""Conversations: one per project of the user, with its documents, requirements and tests."""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..dependencies import owned_conversation
from ..models import Conversation, Requirement

router = APIRouter(prefix="/conversations", tags=["conversations"])


class ConversationResponse(BaseModel):
    id: UUID
    title: str
    ready: bool
    created_at: datetime
    updated_at: datetime
    requirement_count: int


# The count is a subquery, so the same selection serves one or all conversations.
WITH_COUNT = select(
    Conversation.id, Conversation.title, Conversation.ready, Conversation.created_at, Conversation.updated_at,
    select(func.count()).where(Requirement.conversation_id == Conversation.id).scalar_subquery()
    .label("requirement_count"),
)


@router.get("")
async def list_conversations(
    user: UUID = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[ConversationResponse]:
    rows = await db.execute(WITH_COUNT.where(Conversation.user_id == user).order_by(Conversation.created_at.desc()))
    return [ConversationResponse(**row._mapping) for row in rows]


@router.get("/{conversation_id}")
async def get_conversation(
    conversation: Conversation = Depends(owned_conversation), db: AsyncSession = Depends(get_db)
) -> ConversationResponse:
    row = (await db.execute(WITH_COUNT.where(Conversation.id == conversation.id))).one()
    return ConversationResponse(**row._mapping)


@router.delete("/{conversation_id}")
async def delete_conversation(
    conversation: Conversation = Depends(owned_conversation), db: AsyncSession = Depends(get_db)
) -> dict:
    """Deletes the conversation with its documents, requirements, tests and messages."""
    await db.delete(conversation)
    await db.commit()
    return {"status": "deleted", "conversation_id": str(conversation.id)}


@router.patch("/{conversation_id}/title")
async def rename_conversation(
    title: str, conversation: Conversation = Depends(owned_conversation), db: AsyncSession = Depends(get_db)
) -> dict:
    conversation.title = title.strip() or conversation.title
    await db.commit()
    return {"status": "updated", "conversation_id": str(conversation.id), "title": conversation.title}
