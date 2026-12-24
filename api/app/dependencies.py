"""Checks shared by the addresses of the API."""
from uuid import UUID

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import get_current_user
from .database import get_db
from .models import Conversation


async def owned_conversation(
    conversation_id: UUID, user: UUID = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> Conversation:
    """The conversation in the address, if it belongs to the user."""
    conversation = await db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user)
    )
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    return conversation


async def current_conversation(
    x_conversation_id: str | None = Header(None),
    user: UUID = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Conversation:
    """The conversation in the x-conversation-id header, if it belongs to the user."""
    try:
        conversation_id = UUID(x_conversation_id or "")
    except ValueError:
        raise HTTPException(400, "The x-conversation-id header is missing or invalid")
    return await owned_conversation(conversation_id, user, db)
