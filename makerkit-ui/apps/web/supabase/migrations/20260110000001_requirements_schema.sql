-- Requirements Engineering Platform - Initial Schema
-- Database: Supabase PostgreSQL
-- Purpose: Migrate from file-based JSONL to proper relational storage

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgvector";

-- ============================================
-- Table: conversations
-- Purpose: Track user conversations/sessions for requirements analysis
-- ============================================
CREATE TABLE conversations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'Conversation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ready BOOLEAN NOT NULL DEFAULT FALSE,
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_conversations_user_id ON conversations(user_id);
CREATE INDEX idx_conversations_created_at ON conversations(created_at DESC);

-- ============================================
-- Table: documents
-- Purpose: Track uploaded PDF/DOCX files
-- ============================================
CREATE TABLE documents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    file_hash TEXT NOT NULL,
    parser_type TEXT NOT NULL, -- 'pdf', 'docx', 'txt', etc.
    chunk_count INTEGER NOT NULL DEFAULT 0,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_documents_conversation_id ON documents(conversation_id);
CREATE INDEX idx_documents_file_hash ON documents(file_hash);

-- ============================================
-- Table: requirements
-- Purpose: Store extracted requirements from documents
-- ============================================
CREATE TABLE requirements (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    req_id TEXT NOT NULL, -- e.g., 'REQ-001', 'AUTO-0001'
    title TEXT,
    text TEXT NOT NULL,
    rtype_primary TEXT NOT NULL DEFAULT 'other',
    rtypes TEXT[] DEFAULT ARRAY[]::TEXT[],
    priority TEXT NOT NULL DEFAULT 'unspecified', -- 'must', 'should', 'may', 'unspecified'
    anchors JSONB NOT NULL DEFAULT '[]'::jsonb, -- array of {kind, value}
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb,
    UNIQUE(conversation_id, req_id)
);

CREATE INDEX idx_requirements_conversation_id ON requirements(conversation_id);
CREATE INDEX idx_requirements_req_id ON requirements(req_id);
CREATE INDEX idx_requirements_rtype_primary ON requirements(rtype_primary);
CREATE INDEX idx_requirements_text_gin ON requirements USING gin(to_tsvector('english', text));

-- ============================================
-- Table: embeddings
-- Purpose: Store vector embeddings for semantic search
-- ============================================
CREATE TABLE embeddings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    requirement_id UUID NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL, -- e.g., 'nomic-embed-text'
    embedding vector(768), -- adjust dimension based on model
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(requirement_id, model_name)
);

CREATE INDEX idx_embeddings_conversation_id ON embeddings(conversation_id);
CREATE INDEX idx_embeddings_requirement_id ON embeddings(requirement_id);
-- Vector similarity search index (HNSW for better performance)
CREATE INDEX idx_embeddings_vector ON embeddings USING hnsw (embedding vector_cosine_ops);

-- ============================================
-- Table: test_cases
-- Purpose: Store generated test cases from requirements
-- ============================================
CREATE TABLE test_cases (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    requirement_id UUID NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    test_id TEXT NOT NULL, -- e.g., 'TEST-001-01'
    title TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'unspecified',
    rtypes TEXT[] DEFAULT ARRAY[]::TEXT[],
    steps JSONB NOT NULL DEFAULT '[]'::jsonb, -- array of step strings
    expected TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb,
    UNIQUE(conversation_id, test_id)
);

CREATE INDEX idx_test_cases_conversation_id ON test_cases(conversation_id);
CREATE INDEX idx_test_cases_requirement_id ON test_cases(requirement_id);
CREATE INDEX idx_test_cases_test_id ON test_cases(test_id);

-- ============================================
-- Table: chat_messages
-- Purpose: Store Q&A chat history
-- ============================================
CREATE TABLE chat_messages (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    citations JSONB DEFAULT '[]'::jsonb, -- array of citation objects
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_chat_messages_conversation_id ON chat_messages(conversation_id);
CREATE INDEX idx_chat_messages_created_at ON chat_messages(created_at);

-- ============================================
-- Table: ingestion_runs
-- Purpose: Track ingestion pipeline runs (MLflow metadata)
-- ============================================
CREATE TABLE ingestion_runs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    mlflow_run_id TEXT,
    requirements_extracted INTEGER NOT NULL DEFAULT 0,
    elapsed_sec NUMERIC(10, 3),
    status TEXT NOT NULL DEFAULT 'success', -- 'success', 'failed', 'partial'
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_ingestion_runs_conversation_id ON ingestion_runs(conversation_id);
CREATE INDEX idx_ingestion_runs_mlflow_run_id ON ingestion_runs(mlflow_run_id);

-- ============================================
-- Row Level Security (RLS) Policies
-- Purpose: Ensure users can only access their own data
-- ============================================

-- Enable RLS on all tables
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE requirements ENABLE ROW LEVEL SECURITY;
ALTER TABLE embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE test_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingestion_runs ENABLE ROW LEVEL SECURITY;

-- Conversations: users can only access their own
CREATE POLICY conversations_user_access ON conversations
    FOR ALL
    USING (auth.uid() = user_id);

-- Documents: access via conversation ownership
CREATE POLICY documents_user_access ON documents
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM conversations
            WHERE conversations.id = documents.conversation_id
            AND conversations.user_id = auth.uid()
        )
    );

-- Requirements: access via conversation ownership
CREATE POLICY requirements_user_access ON requirements
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM conversations
            WHERE conversations.id = requirements.conversation_id
            AND conversations.user_id = auth.uid()
        )
    );

-- Embeddings: access via conversation ownership
CREATE POLICY embeddings_user_access ON embeddings
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM conversations
            WHERE conversations.id = embeddings.conversation_id
            AND conversations.user_id = auth.uid()
        )
    );

-- Test cases: access via conversation ownership
CREATE POLICY test_cases_user_access ON test_cases
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM conversations
            WHERE conversations.id = test_cases.conversation_id
            AND conversations.user_id = auth.uid()
        )
    );

-- Chat messages: access via conversation ownership
CREATE POLICY chat_messages_user_access ON chat_messages
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM conversations
            WHERE conversations.id = chat_messages.conversation_id
            AND conversations.user_id = auth.uid()
        )
    );

-- Ingestion runs: access via conversation ownership
CREATE POLICY ingestion_runs_user_access ON ingestion_runs
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM conversations
            WHERE conversations.id = ingestion_runs.conversation_id
            AND conversations.user_id = auth.uid()
        )
    );

-- ============================================
-- Triggers for updated_at timestamps
-- ============================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_conversations_updated_at
    BEFORE UPDATE ON conversations
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================
-- Utility Functions
-- ============================================

-- Function to perform semantic search using pgvector
CREATE OR REPLACE FUNCTION search_requirements_by_embedding(
    p_conversation_id UUID,
    p_query_embedding vector(768),
    p_limit INTEGER DEFAULT 5
)
RETURNS TABLE (
    requirement_id UUID,
    req_id TEXT,
    text TEXT,
    similarity FLOAT
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        r.id,
        r.req_id,
        r.text,
        1 - (e.embedding <=> p_query_embedding) AS similarity
    FROM embeddings e
    JOIN requirements r ON r.id = e.requirement_id
    WHERE e.conversation_id = p_conversation_id
    ORDER BY e.embedding <=> p_query_embedding
    LIMIT p_limit;
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- Comments for documentation
-- ============================================
COMMENT ON TABLE conversations IS 'User conversation sessions for requirements analysis';
COMMENT ON TABLE documents IS 'Uploaded PDF/DOCX files with metadata';
COMMENT ON TABLE requirements IS 'Extracted requirements from documents';
COMMENT ON TABLE embeddings IS 'Vector embeddings for semantic search (replaces FAISS)';
COMMENT ON TABLE test_cases IS 'Generated test cases with traceability to requirements';
COMMENT ON TABLE chat_messages IS 'Q&A chat history with citations';
COMMENT ON TABLE ingestion_runs IS 'MLflow tracking for ingestion pipeline runs';
