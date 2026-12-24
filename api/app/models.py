# api/app/models.py
"""
SQLAlchemy ORM models for Supabase PostgreSQL database.
"""
from sqlalchemy import (
    Column, Text, Integer, BigInteger, Boolean, TIMESTAMP, 
    ForeignKey, ARRAY, Numeric, Index, UniqueConstraint, CheckConstraint, Uuid, JSON
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy.types import TypeDecorator
import uuid

from .database import Base

# --- Multi-Database Compatibility Helpers ---

# JSON: Use JSONB on Postgres, generic JSON on others (SQLite)
JSON_TYPE = JSON().with_variant(JSONB, "postgresql")

# Text list: native ARRAY on Postgres, JSON on SQLite (used by the tests)
TEXT_LIST = ARRAY(Text).with_variant(JSON(), "sqlite")

# UUID: Use native UUID on Postgres, CHAR(32)/Standard Uuid on others
# SQLAlchemy 2.0 'Uuid' type handles this automatically (native on PG, CHAR on SQLite)
# But we need to match existing 'uuid' imports if used elsewhere.
# We will use sqlalchemy.Uuid which is standard.

# Vector: Use pgvector on Postgres, generic JSON/Array on others
try:
    from pgvector.sqlalchemy import Vector as PgVector
except ImportError:
    PgVector = None

class SafeVector(TypeDecorator):
    """
    Vector type that uses pgvector on Postgres and JSON on SQLite.
    """
    impl = JSON
    cache_ok = True

    def __init__(self, dim):
        self.dim = dim
        super().__init__()

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql" and PgVector:
            return dialect.type_descriptor(PgVector(self.dim))
        return dialect.type_descriptor(JSON())


class Conversation(Base):
    __tablename__ = "conversations"
    
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), nullable=False, index=True)
    title = Column(Text, nullable=False, default="Conversation")
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), index=True)
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    ready = Column(Boolean, nullable=False, default=False)
    meta = Column("metadata", JSON_TYPE, default={})
    
    # Relationships
    documents = relationship("Document", back_populates="conversation", cascade="all, delete-orphan")
    requirements = relationship("Requirement", back_populates="conversation", cascade="all, delete-orphan")
    embeddings = relationship("Embedding", back_populates="conversation", cascade="all, delete-orphan")
    test_cases = relationship("TestCase", back_populates="conversation", cascade="all, delete-orphan")
    chat_messages = relationship("ChatMessage", back_populates="conversation", cascade="all, delete-orphan")
    ingestion_runs = relationship("IngestionRun", back_populates="conversation", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"
    
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name = Column(Text, nullable=False)
    file_size_bytes = Column(BigInteger, nullable=False)
    file_hash = Column(Text, nullable=False, index=True)
    parser_type = Column(Text, nullable=False)
    chunk_count = Column(Integer, nullable=False, default=0)
    uploaded_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    meta = Column("metadata", JSON_TYPE, default={})
    
    # Relationships
    conversation = relationship("Conversation", back_populates="documents")
    requirements = relationship("Requirement", back_populates="document")
    ingestion_runs = relationship("IngestionRun", back_populates="document")


class Requirement(Base):
    __tablename__ = "requirements"
    
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    req_id = Column(Text, nullable=False, index=True)
    title = Column(Text, nullable=True)
    text = Column(Text, nullable=False)
    rtype_primary = Column(Text, nullable=False, default="other", index=True)
    rtypes = Column(TEXT_LIST, default=[])
    priority = Column(Text, nullable=False, default="unspecified")
    anchors = Column(JSON_TYPE, nullable=False, default=[])
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    meta = Column("metadata", JSON_TYPE, default={})
    
    __table_args__ = (
        UniqueConstraint("conversation_id", "req_id", name="uq_conversation_req_id"),
        CheckConstraint(
            "priority IN ('must', 'should', 'may', 'unspecified')",
            name="ck_requirement_priority"
        ),
    )
    
    # Relationships
    conversation = relationship("Conversation", back_populates="requirements")
    document = relationship("Document", back_populates="requirements")
    embeddings = relationship("Embedding", back_populates="requirement", cascade="all, delete-orphan")
    test_cases = relationship("TestCase", back_populates="requirement", cascade="all, delete-orphan")
    
    # Full-text search index (GIN)
    __table_args__ = (
        Index("idx_requirements_text_gin", text, postgresql_using="gin", postgresql_ops={"text": "gin_trgm_ops"}),
    ) + __table_args__


class Embedding(Base):
    __tablename__ = "embeddings"
    
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_id = Column(Uuid(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False, index=True)
    model_name = Column(Text, nullable=False)
    embedding = Column(SafeVector(1024))  # Adjust dimension based on model
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    
    __table_args__ = (
        UniqueConstraint("requirement_id", "model_name", name="uq_requirement_model"),
        # HNSW index for vector similarity search
        Index("idx_embeddings_vector", "embedding", postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"}),
    )
    
    # Relationships
    conversation = relationship("Conversation", back_populates="embeddings")
    requirement = relationship("Requirement", back_populates="embeddings")


class TestCase(Base):
    __tablename__ = "test_cases"
    
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_id = Column(Uuid(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False, index=True)
    test_id = Column(Text, nullable=False, index=True)
    title = Column(Text, nullable=False)
    priority = Column(Text, nullable=False, default="unspecified")
    rtypes = Column(TEXT_LIST, default=[])
    steps = Column(JSON_TYPE, nullable=False, default=[])
    expected = Column(Text, nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    
    # Interactive editing fields
    status = Column(Text, nullable=False, default="pending", index=True)  # pending, approved, rejected
    is_manual = Column(Boolean, nullable=False, default=False)  # True if manually created by user
    is_edited = Column(Boolean, nullable=False, default=False)  # True if modified after generation
    version = Column(Integer, nullable=False, default=1)  # Increments on regeneration
    
    meta = Column("metadata", JSON_TYPE, default={})
    
    __table_args__ = (
        UniqueConstraint("conversation_id", "test_id", name="uq_conversation_test_id"),
        CheckConstraint(
            "priority IN ('must', 'should', 'may', 'unspecified')",
            name="ck_testcase_priority"
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_testcase_status"
        ),
    )
    
    # Relationships
    conversation = relationship("Conversation", back_populates="test_cases")
    requirement = relationship("Requirement", back_populates="test_cases")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    citations = Column(JSON_TYPE, default=[])
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), index=True)
    meta = Column("metadata", JSON_TYPE, default={})
    
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_chatmessage_role"
        ),
    )
    
    # Relationships
    conversation = relationship("Conversation", back_populates="chat_messages")


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    mlflow_run_id = Column(Text, nullable=True, index=True)
    requirements_extracted = Column(Integer, nullable=False, default=0)
    elapsed_sec = Column(Numeric(10, 3), nullable=True)
    status = Column(Text, nullable=False, default="success")
    error_message = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    meta = Column("metadata", JSON_TYPE, default={})
    
    __table_args__ = (
        CheckConstraint(
            "status IN ('success', 'failed', 'partial')",
            name="ck_ingestionrun_status"
        ),
    )
    
    # Relationships
    conversation = relationship("Conversation", back_populates="ingestion_runs")
    document = relationship("Document", back_populates="ingestion_runs")
