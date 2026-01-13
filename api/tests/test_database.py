# api/tests/test_database.py
"""
Tests for database connectivity and models.
"""
import pytest
from sqlalchemy import select
from uuid import uuid4

from app.models import Conversation, Requirement, Document, TestCase, ChatMessage


@pytest.mark.asyncio
@pytest.mark.integration
class TestDatabaseModels:
    """Integration tests for database models."""
    
    async def test_create_conversation(self, test_db):
        """Test creating a conversation."""
        user_id = uuid4()
        conversation = Conversation(
            user_id=user_id,
            title="Test Conversation"
        )
        
        test_db.add(conversation)
        await test_db.commit()
        await test_db.refresh(conversation)
        
        assert conversation.id is not None
        assert conversation.user_id == user_id
        assert conversation.title == "Test Conversation"
        assert conversation.ready is False  # Default value
    
    async def test_create_requirement(self, test_db):
        """Test creating a requirement linked to a conversation."""
        # Create conversation first
        user_id = uuid4()
        conversation = Conversation(user_id=user_id, title="Test")
        test_db.add(conversation)
        await test_db.flush()
        
        # Create requirement
        requirement = Requirement(
            conversation_id=conversation.id,
            req_id="REQ-001",
            text="The system shall do something",
            rtype_primary="functional",
            priority="must"
        )
        
        test_db.add(requirement)
        await test_db.commit()
        await test_db.refresh(requirement)
        
        assert requirement.id is not None
        assert requirement.req_id == "REQ-001"
        assert requirement.conversation_id == conversation.id
    
    async def test_conversation_cascade_delete(self, test_db):
        """Test that deleting a conversation cascades to requirements."""
        # Create conversation with requirement
        user_id = uuid4()
        conversation = Conversation(user_id=user_id, title="Test")
        test_db.add(conversation)
        await test_db.flush()
        
        requirement = Requirement(
            conversation_id=conversation.id,
            req_id="REQ-001",
            text="Test requirement"
        )
        test_db.add(requirement)
        await test_db.commit()
        
        # Delete conversation
        await test_db.delete(conversation)
        await test_db.commit()
        
        # Verify requirement was also deleted
        result = await test_db.execute(
            select(Requirement).where(Requirement.conversation_id == conversation.id)
        )
        assert result.scalar_one_or_none() is None
    
    async def test_unique_req_id_per_conversation(self, test_db):
        """Test that req_id must be unique within a conversation."""
        user_id = uuid4()
        conversation = Conversation(user_id=user_id, title="Test")
        test_db.add(conversation)
        await test_db.flush()
        
        # Create first requirement
        req1 = Requirement(
            conversation_id=conversation.id,
            req_id="REQ-001",
            text="First requirement"
        )
        test_db.add(req1)
        await test_db.commit()
        
        # Try to create duplicate
        req2 = Requirement(
            conversation_id=conversation.id,
            req_id="REQ-001",  # Duplicate!
            text="Second requirement"
        )
        test_db.add(req2)
        
        with pytest.raises(Exception):  # Should raise integrity error
            await test_db.commit()
    
    async def test_chat_message_creation(self, test_db):
        """Test creating chat messages."""
        user_id = uuid4()
        conversation = Conversation(user_id=user_id, title="Test")
        test_db.add(conversation)
        await test_db.flush()
        
        # Create user message
        message = ChatMessage(
            conversation_id=conversation.id,
            role="user",
            content="What is REQ-001?",
            citations=[]
        )
        test_db.add(message)
        await test_db.commit()
        await test_db.refresh(message)
        
        assert message.id is not None
        assert message.role == "user"
        assert message.content == "What is REQ-001?"
