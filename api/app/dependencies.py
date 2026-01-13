# api/app/dependencies.py
"""
FastAPI dependencies for database, authentication, and authorization.
"""
from fastapi import Depends, HTTPException, status, Path
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from uuid import UUID

from .database import get_db
from .auth import get_current_user, get_optional_user
from .models import Conversation


async def require_conversation_access(
    conversation_id: UUID = Path(...),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Conversation:
    """
    Dependency to verify user has access to a conversation.
    
    Validates:
    - Conversation exists
    - User owns the conversation
    
    Usage:
        @router.post("/conversation/{conversation_id}/action")
        async def action(conversation: Conversation = Depends(require_conversation_access)):
            # conversation is guaranteed to exist and belong to current user
            pass
    
    Args:
        conversation_id: Conversation UUID from path parameter
        user: Current authenticated user
        db: Database session
        
    Returns:
        Conversation: The conversation object
        
    Raises:
        HTTPException: 404 if not found, 403 if access denied
    """
    user_id = UUID(user["user_id"])
    
    # Query conversation
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id
        )
    )
    conversation = result.scalar_one_or_none()
    
    if not conversation:
        # Check if conversation exists at all
        result_any = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        exists = result_any.scalar_one_or_none()
        
        if exists:
            # Exists but user doesn't own it
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this conversation"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found"
            )
    
    return conversation


async def get_or_create_conversation(
    conversation_id: Optional[str],
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Conversation:
    """
    Get existing conversation or create a new one.
    Used for endpoints that accept optional conversation_id in headers.
    
    Usage:
        @router.post("/ingest")
        async def ingest(
            conversation: Conversation = Depends(get_or_create_conversation),
            x_conversation_id: Optional[str] = Header(None)
        ):
            # conversation is guaranteed to exist
            pass
    
    Args:
        conversation_id: Optional conversation UUID from header
        user: Current authenticated user
        db: Database session
        
    Returns:
        Conversation: Existing or newly created conversation
    """
    user_id = UUID(user["user_id"])
    
    if conversation_id:
        # Try to get existing conversation
        try:
            conv_uuid = UUID(conversation_id)
            result = await db.execute(
                select(Conversation).where(
                    Conversation.id == conv_uuid,
                    Conversation.user_id == user_id
                )
            )
            conversation = result.scalar_one_or_none()
            
            if conversation:
                return conversation
            else:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Conversation {conversation_id} not found or access denied"
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid conversation ID format: {conversation_id}"
            )
    
    # Create new conversation
    conversation = Conversation(
        user_id=user_id,
        title="New Conversation",
        ready=False
    )
    db.add(conversation)
    await db.flush()  # Get ID without committing
    await db.refresh(conversation)
    
    return conversation
