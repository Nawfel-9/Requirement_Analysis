# api/app/routers/conversations.py
"""
Conversation management endpoints.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import List
from pydantic import BaseModel
from datetime import datetime
from uuid import UUID

from ..database import get_db
from ..auth import get_current_user
from ..dependencies import require_conversation_access
from ..models import Conversation

router = APIRouter(prefix="/conversations", tags=["conversations"])


class ConversationResponse(BaseModel):
    id: str
    title: str
    ready: bool
    created_at: datetime
    updated_at: datetime
    requirement_count: int | None = None


@router.get("", response_model=List[ConversationResponse])
async def list_conversations(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List all conversations for the current user.
    """
    user_id = UUID(user["user_id"])
    
    # Get conversations with requirement count
    from ..models import Requirement
    
    result = await db.execute(
        select(Conversation, func.count(Requirement.id).label("req_count"))
        .outerjoin(Requirement, Conversation.id == Requirement.conversation_id)
        .where(Conversation.user_id == user_id)
        .group_by(Conversation.id)
        .order_by(Conversation.created_at.desc())
    )
    
    conversations = []
    for conv, req_count in result:
        conversations.append(ConversationResponse(
            id=str(conv.id),
            title=conv.title,
            ready=conv.ready,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            requirement_count=req_count or 0
        ))
    
    return conversations


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation: Conversation = Depends(require_conversation_access),
    db: AsyncSession = Depends(get_db),
):
    """
    Get details of a specific conversation.
    """
    from ..models import Requirement
    
    # Count requirements
    req_count = await db.scalar(
        select(func.count())
        .select_from(Requirement)
        .where(Requirement.conversation_id == conversation.id)
    )
    
    return ConversationResponse(
        id=str(conversation.id),
        title=conversation.title,
        ready=conversation.ready,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        requirement_count=req_count or 0
    )


@router.delete("/{conversation_id}")
async def delete_conversation(
    conversation: Conversation = Depends(require_conversation_access),
    db: AsyncSession = Depends(get_db),
):
    """
    Delete a conversation and all related data.
    CASCADE constraints handle deletion of:
    - documents, requirements, embeddings, test_cases, chat_messages, ingestion_runs
    """
    conv_id = conversation.id
    title = conversation.title
    
    await db.delete(conversation)
    await db.commit()
    
    return {
        "status": "deleted",
        "conversation_id": str(conv_id),
        "title": title,
        "message": "Conversation and all related data deleted successfully"
    }


@router.patch("/{conversation_id}/title")
async def update_conversation_title(
    title: str,
    conversation: Conversation = Depends(require_conversation_access),
    db: AsyncSession = Depends(get_db),
):
    """
    Update conversation title.
    """
    conversation.title = title.strip()
    await db.commit()
    await db.refresh(conversation)
    
    return {
        "status": "updated",
        "conversation_id": str(conversation.id),
        "title": conversation.title
    }
