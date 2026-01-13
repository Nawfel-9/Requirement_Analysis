-- Migration for Mistral AI (1024 dimensions)
-- WARNING: This will TRUNCATE existing embeddings as they are incompatible.

BEGIN;

-- 1. Clear incompatible embeddings
TRUNCATE TABLE embeddings CASCADE;

-- 2. Alter column to 1024 dimensions
-- Drop index first if strictly necessary, but pgvector generally handles it or we might need to recreate it.
DROP INDEX IF EXISTS idx_embeddings_vector;

ALTER TABLE embeddings 
    ALTER COLUMN embedding TYPE vector(1024);

-- 3. Recreate index
CREATE INDEX idx_embeddings_vector ON embeddings USING hnsw (embedding vector_cosine_ops);

-- 4. Update Search Function
CREATE OR REPLACE FUNCTION search_requirements_by_embedding(
    p_conversation_id UUID,
    p_query_embedding vector(1024),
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

COMMIT;
