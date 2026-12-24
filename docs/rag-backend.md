# RAG Backend Architecture

> **Audience**: Engineers onboarding to the project, researchers reviewing correctness and traceability, maintainers debugging RAG accuracy issues.  
> **Scope**: System-level explanation of data flow, database constraints, retrieval mechanics, and traceability guarantees.  
> **Complementary to**: [README.md](../README.md), which covers setup.

---

## Table of Contents

1. [Positioning Within the System](#1-positioning-within-the-system)
2. [Document Ingestion as RAG Input](#2-document-ingestion-as-rag-input)
3. [Core Database Concepts](#3-core-database-concepts)
4. [Requirements as First-Class Database Entities](#4-requirements-as-first-class-database-entities)
5. [Embeddings & Vector Storage](#5-embeddings--vector-storage)
6. [Query → Retrieval → Context Assembly](#6-query--retrieval--context-assembly)
7. [Answer Generation, Citations & Persistence](#7-answer-generation-citations--persistence)
8. [Confidence & Reliability Signals](#8-confidence--reliability-signals)
9. [From RAG Output to Test Case Generation](#9-from-rag-output-to-test-case-generation)
10. [Known Limitations & Design Trade-offs](#10-known-limitations--design-trade-offs)
11. [Mental Model Summary](#11-mental-model-summary)

---

## 1. Positioning Within the System

### 1.1 Component Responsibilities

| Component | Responsibility | Does NOT Handle |
|-----------|---------------|-----------------|
| **Next.js Frontend** | UI rendering, user interactions, file upload, conversation display | Document parsing, embedding generation, LLM calls |
| **FastAPI Backend (RAG)** | Ingestion, requirement extraction, embedding generation, retrieval, answer synthesis, test generation | User authentication token issuance, session management |
| **Supabase Auth** | JWT token issuance, user identity management | Data ownership enforcement at query level |
| **PostgreSQL + pgvector** | Persistent storage, vector similarity search, constraint enforcement | Semantic understanding of content |
| **Mistral AI** | Text embeddings, answer generation, requirement classification | Deterministic extraction, authoritative ID assignment |

### 1.2 RAG Backend Boundary

The RAG backend is responsible for:

- Accepting uploaded documents (PDF, DOCX, TXT, MD)
- Extracting text and identifying requirement boundaries
- Assigning authoritative requirement IDs
- Generating and storing vector embeddings
- Executing similarity-based retrieval
- Synthesizing grounded answers with citations
- Generating test cases from requirements

The RAG backend explicitly does **NOT**:

- Issue or validate authentication tokens (Supabase handles JWT validation)
- Render UI or manage client-side state
- Store raw document files permanently (only extracted content persists)
- Guarantee LLM response correctness (answers are "best effort" grounded synthesis)

### 1.3 Multi-Tenancy Model

All data is scoped to a **user** and further partitioned by **conversation**. The backend enforces this at the query level by filtering on `user_id` extracted from the validated JWT token. Cross-user data access is architecturally prevented by WHERE clause filtering, not row-level security policies.

---

## 2. Document Ingestion as RAG Input

### 2.1 Conceptual Stages

Document ingestion transforms an uploaded file into queryable, traceable requirement units through these stages:

```
Uploaded File
    │
    ▼
┌─────────────────────────────────────┐
│  1. Text Extraction (Deterministic) │
│     PDF → pypdf page extraction     │
│     DOCX → paragraph extraction     │
│     TXT/MD → line-by-line           │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  2. Chunking with Anchors           │
│     Each line/paragraph tagged with │
│     source location (page, line)    │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  3. Requirement Detection           │
│     Regex patterns (deterministic)  │
│     LLM pattern discovery (fallback)│
│     Modal verb detection (implicit) │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  4. Classification                  │
│     Keyword lexicon (deterministic) │
│     LLM classification (fallback)   │
└─────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────┐
│  5. Embedding Generation            │
│     Mistral AI mistral-embed model  │
│     1024-dimensional vectors        │
└─────────────────────────────────────┘
    │
    ▼
  Persisted Requirements + Embeddings
```

### 2.2 Deterministic vs LLM-Assisted Steps

| Stage | Primary Method | Fallback | Determinism |
|-------|---------------|----------|-------------|
| Text extraction | pypdf, python-docx | None | **Deterministic** |
| Requirement ID detection | Regex patterns from `id_patterns.yaml` | LLM pattern discovery | Regex: **Deterministic**, LLM: Non-deterministic |
| Priority assignment | Modal verb regex (shall/must/should/may) | None | **Deterministic** |
| Requirement classification | Keyword lexicon (`automotive_types.yaml`) | LLM classification | Lexicon: **Deterministic**, LLM: Non-deterministic |
| Embedding generation | Mistral AI | None | Non-deterministic (model-dependent) |

### 2.3 Requirement ID as Authoritative Anchor

The requirement ID (`req_id`) is the **primary traceability anchor** in this system:

- IDs are extracted from source documents using configurable regex patterns
- If no pattern matches, IDs are auto-generated as `AUTO-XXXX`
- Once assigned, the ID is immutable for that requirement instance
- IDs enable citation linkage: answers reference `[REQ-001]`, tests trace to `REQ-001`

**Pattern matching priority**: Patterns in `id_patterns.yaml` are evaluated in order. The first matching pattern determines the ID format. Supported formats include:

- Automotive: `FSR-001`, `SYS-REQ-001`, `HMI-042`, `DIAG-123`
- General: `REQ-001`, `SPEC-001`, `FR-001`, `NFR-002`
- Agile: `US-123`, `STORY-456`, `PROJ-789` (JIRA-style)
- Section numbers at the start of a line: `3.1.1`, `4.2.3.1`

An ID mentioned in the middle of a sentence ("as stated in REQ-001") also starts a new requirement, with a suffix (`REQ-001-1`).

### 2.4 Guarantees and Assumptions

**Guarantees**:
- Every persisted requirement has a non-null `req_id`
- Every requirement is scoped to exactly one conversation
- Anchors preserve source location for traceability

**Assumptions**:
- Input documents contain identifiable requirement text
- Requirement IDs are unique within a document (duplicates get suffixed)
- The embedding model produces semantically meaningful vectors

---

## 3. Core Database Concepts

### 3.1 Why Persistence is Required for RAG

RAG correctness depends on:

1. **Stable identity**: Requirements must have persistent IDs for citation
2. **Pre-computed embeddings**: Vector search requires stored embeddings
3. **Scoping**: User queries must only retrieve their own data
4. **Traceability**: Test cases must reference specific requirement records

Without persistence, each query would require re-processing the source document, losing identity consistency and adding unacceptable latency.

### 3.2 Why RAG Correctness Depends on Schema Design

The schema enforces:

- **Uniqueness**: No duplicate requirement IDs within a conversation
- **Referential integrity**: Embeddings and tests must reference valid requirements
- **Cascade deletion**: Deleting a conversation removes all dependent data
- **Constrained values**: Priorities and statuses are restricted to valid enumerations

### 3.3 Entity Overview

#### Conversation

| Aspect | Description |
|--------|-------------|
| **Concept** | A workspace scoping documents, requirements, and interactions for a single user session |
| **RAG Role** | Top-level container for all scoped data; defines retrieval boundary |
| **Key Fields** | `id` (UUID), `user_id` (owner), `title`, `ready` (ingestion complete flag) |
| **Scoping** | All queries filter by `conversation_id` AND `user_id` |
| **Relationships** | Contains: Documents, Requirements, Embeddings, TestCases, ChatMessages |

#### Document

| Aspect | Description |
|--------|-------------|
| **Concept** | A single uploaded file that has been processed |
| **RAG Role** | Source provenance for requirements; enables "which file did this come from?" |
| **Key Fields** | `file_name`, `file_hash` (SHA-256), `parser_type`, `chunk_count` |
| **Scoping** | Belongs to exactly one Conversation |
| **Relationships** | Parent of Requirements extracted from it |

#### Requirement

| Aspect | Description |
|--------|-------------|
| **Concept** | A single requirement statement extracted from a document |
| **RAG Role** | The fundamental retrieval unit; what embeddings represent and citations reference |
| **Key Fields** | `req_id` (authoritative ID), `text` (full content), `rtype_primary` (classification), `priority`, `anchors` (source locations) |
| **Scoping** | Unique `req_id` per conversation (enforced by constraint) |
| **Relationships** | Has Embeddings (for retrieval), has TestCases (traceability) |

#### Embedding

| Aspect | Description |
|--------|-------------|
| **Concept** | A vector representation of a requirement's text |
| **RAG Role** | Enables semantic similarity search; the core of RAG retrieval |
| **Key Fields** | `embedding` (1024-dim vector), `model_name`, `requirement_id` |
| **Scoping** | One embedding per requirement per model (enforced by constraint) |
| **Relationships** | References exactly one Requirement |

#### TestCase

| Aspect | Description |
|--------|-------------|
| **Concept** | A test case generated from or linked to a requirement |
| **RAG Role** | Downstream consumer of RAG-extracted requirements; preserves traceability |
| **Key Fields** | `test_id`, `requirement_id` (FK), `steps`, `expected`, `status` (pending/approved/rejected), `is_manual`, `version` |
| **Scoping** | Unique `test_id` per conversation |
| **Relationships** | References exactly one Requirement |

#### ChatMessage

| Aspect | Description |
|--------|-------------|
| **Concept** | A user question or assistant response in Q&A interaction |
| **RAG Role** | Stores conversation history and citations for audit/debugging |
| **Key Fields** | `role` (user/assistant), `content`, `citations` (JSON array of cited requirements) |
| **Scoping** | Belongs to exactly one Conversation |
| **Relationships** | Citations reference Requirements by `req_id` |

#### IngestionRun

| Aspect | Description |
|--------|-------------|
| **Concept** | A record of a document processing execution |
| **RAG Role** | Audit trail for ingestion; debugging failed or partial runs |
| **Key Fields** | `status` (success/failed/partial), `requirements_extracted`, `elapsed_sec` |
| **Scoping** | Belongs to Conversation and optionally Document |
| **Relationships** | Links to source Document |

---

## 4. Requirements as First-Class Database Entities

### 4.1 Why Requirements Are Stored Explicitly

Requirements are **not** re-extracted at query time because:

1. **Identity stability**: The same document parsed twice might yield different chunk boundaries
2. **Embedding consistency**: Embeddings reference specific requirement records
3. **Traceability**: Test cases and citations must reference stable IDs
4. **Performance**: Re-extraction would add seconds of latency per query

### 4.2 Identity Preservation: Ingestion to Retrieval

```
Document Upload
    │
    ▼
Requirement Extracted ──────────────────────┐
    │                                       │
    │  ┌─────────────────────────────────┐  │
    │  │ req_id = "REQ-001" assigned     │  │
    │  │ UUID generated                   │  │
    │  │ Persisted to requirements table │  │
    │  └─────────────────────────────────┘  │
    │                                       │
    ▼                                       ▼
Embedding Generated ◄────────────────── Requirement UUID
    │
    ▼
Query Submitted
    │
    ▼
Vector Search Returns Requirement UUIDs
    │
    ▼
Requirements Fetched by UUID ─────────────► req_id used in citation
```

The `req_id` flows through the entire pipeline without transformation.

### 4.3 Schema Constraints Preventing Data Corruption

| Constraint | Prevents |
|------------|----------|
| `UNIQUE(conversation_id, req_id)` | Duplicate requirement IDs within a conversation |
| `FK(document_id) ON DELETE SET NULL` | Orphaned requirements (document deleted, requirement preserved) |
| `FK(conversation_id) ON DELETE CASCADE` | Orphaned requirements (conversation deleted, everything deleted) |
| `CHECK(priority IN (...))` | Invalid priority values |

### 4.4 Invariants the Schema Enforces

- **One requirement, one conversation**: A requirement cannot exist in multiple conversations
- **One embedding per model per requirement**: Prevents duplicate vectors
- **All requirements have an ID**: `req_id` is NOT NULL
- **Test cases always link to requirements**: `requirement_id` is NOT NULL

---

## 5. Embeddings & Vector Storage

### 5.1 Embedding Lifecycle

```
Requirement Created
    │
    ▼
┌────────────────────────────────────┐
│ Text sent to Mistral AI            │
│ Model: mistral-embed               │
│ Input: requirement.text[:1000]     │
│ Output: 1024-dimensional vector    │
└────────────────────────────────────┘
    │
    ▼
┌────────────────────────────────────┐
│ L2 Normalization Applied           │
│ Enables cosine similarity via      │
│ inner product on normalized vectors│
└────────────────────────────────────┘
    │
    ▼
┌────────────────────────────────────┐
│ Stored in embeddings table         │
│ Uses pgvector VECTOR(1024) type    │
│ HNSW index for fast ANN search     │
└────────────────────────────────────┘
    │
    ▼
Available for Retrieval
```

### 5.2 What an Embedding Row Represents

An embedding row is the **semantic fingerprint** of a requirement:

- It captures meaning, not exact words
- Similar requirements have vectors with high cosine similarity
- The vector is opaque—no human-interpretable dimensions

### 5.3 Metadata Binding

Each embedding is bound to:

| Binding | Purpose |
|---------|---------|
| `requirement_id` (FK) | Links vector to its source text |
| `conversation_id` (FK) | Scopes retrieval to user's data |
| `model_name` | Identifies which model generated the embedding |

This ensures:
- Vectors are never retrieved across conversations
- Model changes can be tracked (though re-embedding would be needed)

### 5.4 Why Cosine Similarity

Cosine similarity measures the angle between vectors, ignoring magnitude:

- Captures semantic similarity regardless of text length
- Normalized vectors allow using inner product (faster in pgvector)
- The `<=>` operator in pgvector computes cosine distance

### 5.5 What the Schema Does NOT Guarantee

- **Semantic correctness**: The embedding model may not capture domain nuances
- **Consistency across model versions**: Changing models invalidates existing embeddings
- **Completeness**: If embedding generation fails, no embedding exists for that requirement

---

## 6. Query → Retrieval → Context Assembly

### 6.1 Query Translation

```
User Question: "What are the safety requirements?"
    │
    ▼
┌────────────────────────────────────┐
│ Embed query using same model       │
│ mistral-embed → 1024-dim vector    │
│ L2 normalize                       │
└────────────────────────────────────┘
    │
    ▼
Query Vector Ready for Search
```

The query is transformed into the same vector space as requirements, enabling similarity comparison.

### 6.2 Database Filtering + Vector Similarity

Retrieval combines:

1. **Hard filter**: `WHERE conversation_id = :conv_id` (security boundary)
2. **Soft ranking**: `ORDER BY embedding <=> :query_vector` (semantic relevance)

This ensures:
- Users only see their own requirements
- Results are ranked by semantic similarity to the question

### 6.3 Retrieval Parameters

| Parameter | Default | Effect |
|-----------|---------|--------|
| `top_k` | 100 | Maximum number of candidates retrieved |
| `min_confidence` | 0.0 | Filter out results below this confidence threshold |
| `use_reranking` | true | Enable LLM-based re-ranking of candidates |

### 6.4 Re-ranking (LLM-as-a-Judge)

When enabled, the top candidates are re-scored by the LLM:

1. Initial retrieval returns `2 × top_k` candidates
2. LLM scores each candidate's relevance to the query (0.0 to 1.0)
3. Scores are blended: `0.7 × rerank_score + 0.3 × embedding_confidence`
4. Final list sorted by blended score, trimmed to `top_k`

**Why re-ranking exists**: Embedding similarity captures semantic proximity, but may miss query-specific relevance. The LLM can assess "does this actually answer the question?"

### 6.5 Fallback: Full-Text Search

If no embeddings exist for a conversation:

1. Query words are used as search terms
2. Case-insensitive `ILIKE` matching on requirement text
3. Results ranked with fixed similarity (0.5)
4. This is a degraded mode—semantic understanding is lost

### 6.6 Context Assembly

Retrieved requirements are formatted for LLM consumption:

```
[REQ-001] (Type: functional_safety, Priority: must)
The system shall detect faults within 50ms and transition to safe state.

[REQ-002] (Type: timing_realtime, Priority: should)
Response time should not exceed 100ms under normal load.

...
```

This structure provides:
- Traceability anchors (`[REQ-001]`)
- Classification context for answer generation
- Priority information for emphasis

---

## 7. Answer Generation, Citations & Persistence

### 7.1 Answer Synthesis

The LLM receives:
- Retrieved requirements as context
- Optional conversation history
- The user's question
- Instructions to cite sources and acknowledge uncertainty

**Prompt contract**:
- Use ONLY the provided context
- Cite requirement IDs inline: `[REQ-001]`
- State explicitly if context doesn't answer the question

### 7.2 Citation Structure

Citations are returned as structured data:

```json
{
  "rank": 1,
  "req_id": "REQ-001",
  "snippet": "The system shall detect faults within 50ms...",
  "similarity": 0.847,
  "confidence": 0.912,
  "confidence_label": "high",
  "rtype": "functional_safety"
}
```

### 7.3 Persistence of Q&A Interactions

Both the question and answer are persisted:

| Field | User Message | Assistant Message |
|-------|--------------|-------------------|
| `role` | "user" | "assistant" |
| `content` | Original question | Generated answer |
| `citations` | Empty | Array of cited requirements |
| `meta` | Empty | `{"confidence": 0.912}` |

### 7.4 Guarantees vs Best Effort

| Aspect | Guarantee | Best Effort |
|--------|-----------|-------------|
| Citations reference valid `req_id` | ✓ Enforced by retrieval | |
| Answer is factually correct | | ✓ Depends on LLM |
| All relevant requirements cited | | ✓ Limited by retrieval |
| Answer acknowledges uncertainty | | ✓ Depends on LLM compliance |

---

## 8. Confidence & Reliability Signals

### 8.1 What Confidence Represents

Confidence is a **calibrated transformation** of cosine similarity:

- Raw similarity: `-1` to `+1` (cosine range)
- Calibrated confidence: `0.0` to `1.0`
- Transformation: `((similarity + 1) / 2) ^ 0.7`

The exponent (0.7) boosts mid-range values, making the scale more intuitive.

### 8.2 Confidence Labels

| Label | Range | Interpretation |
|-------|-------|----------------|
| **high** | ≥ 0.85 | Strong semantic match; likely relevant |
| **medium** | 0.65 – 0.85 | Moderate match; review recommended |
| **low** | < 0.65 | Weak match; may be tangentially related |

### 8.3 Interpretation Guidelines

**For users**:
- High confidence citations are likely to contain the answer
- Low confidence results may require manual review
- Confidence reflects similarity, not factual correctness

**For test generation logic**:
- High confidence requirements are good candidates for test derivation
- Low confidence matches might indicate ambiguous or incomplete requirements

### 8.4 What Confidence Does NOT Imply

- **Factual accuracy**: A high-confidence retrieved requirement may itself be incorrect
- **Completeness**: High confidence doesn't mean all relevant requirements were found
- **LLM agreement**: The LLM may interpret high-confidence context incorrectly

---

## 9. From RAG Output to Test Case Generation

### 9.1 Data Flow: RAG → Test Cases

```
Requirement (persisted)
    │
    ├── req_id: "REQ-001"
    ├── text: "System shall detect faults within 50ms"
    ├── rtype_primary: "functional_safety"
    └── priority: "must"
    │
    ▼
┌────────────────────────────────────┐
│ Test Generation (LLM or Template)  │
│ - Domain guidance based on rtype   │
│ - Priority influences test rigor   │
└────────────────────────────────────┘
    │
    ▼
TestCase (persisted)
    │
    ├── test_id: "TEST-001-01"
    ├── requirement_id: FK → REQ-001
    ├── steps: ["Configure fault injection...", ...]
    ├── expected: "Fault detected in <50ms"
    └── status: "pending"
```

### 9.2 Traceability Preservation

The schema enforces REQ → TEST traceability:

- `TestCase.requirement_id` is a foreign key to `Requirement.id`
- Deleting a requirement cascades to delete its test cases
- The `test_id` is derived from `req_id`: `TEST-{req_id}-{sequence}`

### 9.3 Database Support for Workflow

| Feature | Schema Support |
|---------|---------------|
| **Versioning** | `version` column increments on regeneration |
| **Manual vs Auto** | `is_manual` flag distinguishes user-created tests |
| **Edit tracking** | `is_edited` flag marks modified tests |
| **Approval workflow** | `status` enum: pending, approved, rejected |
| **Regeneration** | Replaces generated tests that nobody reviewed; keeps manual, approved and edited tests |

### 9.4 Risks When RAG Accuracy Degrades

| RAG Failure | Test Generation Impact |
|-------------|----------------------|
| Requirement misclassified | Wrong domain guidance, inappropriate test steps |
| Requirement text truncated | Test doesn't cover full requirement scope |
| Duplicate requirements | Redundant test cases generated |
| Missing requirements | No test coverage for implicit requirements |

---

## 10. Known Limitations & Design Trade-offs

### 10.1 What the Backend Intentionally Does Not Solve

| Limitation | Rationale |
|------------|-----------|
| Multi-document cross-referencing | Conversations are isolated; no global requirement graph |
| Requirement change tracking | Only current state stored; no version history |
| Semantic deduplication | Similar requirements across uploads are not merged |
| Hierarchical requirements | Flat structure; no parent-child relationships |

### 10.2 Trade-offs: Determinism vs Flexibility

| Aspect | Deterministic Approach | Flexible Approach | This System |
|--------|----------------------|-------------------|-------------|
| ID extraction | Regex patterns | LLM extraction | **Regex first**, LLM fallback |
| Classification | Keyword lexicon | LLM classification | **Lexicon first**, LLM fallback |
| Test generation | Templates | LLM generation | **LLM first**, template fallback |

The system prioritizes determinism for reproducibility, with LLM fallback for coverage.

### 10.3 Correctness Dependencies on Upstream Assumptions

| Assumption | If Violated |
|------------|-------------|
| Documents contain structured requirements | Low extraction yield, many AUTO-IDs |
| Requirement IDs follow configured patterns | Patterns not matched, AUTO-IDs assigned |
| Lexicon covers relevant domains | LLM classification used (non-deterministic) |
| Embedding model stable | Re-indexing required after model change |

### 10.4 Explicitly Documented Blind Spots

1. **Table extraction**: PDF table parsing is best-effort; complex tables may not parse correctly
2. **Multi-page requirements**: Requirements spanning page breaks may be split
3. **Image-based PDFs**: No OCR; scanned documents will yield empty results
4. **Non-English content**: Patterns and lexicons are English-focused
5. **Cross-references**: A sentence that mentions another requirement ID is taken for a new requirement
6. **LLM rate limits**: Multiple API keys with round-robin, but still subject to provider limits

---

## 11. Mental Model Summary

### Data Flow

```
Document Upload
    ↓
Text Extraction (deterministic)
    ↓
Requirement Detection (regex → LLM fallback)
    ↓
Classification (lexicon → LLM fallback)
    ↓
Embedding Generation (Mistral AI)
    ↓
Persistence (PostgreSQL + pgvector)
    ↓
Query (embed → vector search → re-rank)
    ↓
Answer Generation (LLM with citations)
    ↓
Test Case Generation (LLM or template)
```

### Persistence Model

- **Conversation**: Top-level container, scoped to user
- **Document**: Source provenance, linked to conversation
- **Requirement**: Atomic retrieval unit, linked to document
- **Embedding**: Vector representation, linked to requirement
- **TestCase**: Downstream artifact, linked to requirement
- **ChatMessage**: Interaction history with citations

### Retrieval Mechanics

- Query embedded with same model as requirements
- Vector similarity search within conversation boundary
- Optional LLM re-ranking for query-specific relevance
- Confidence calibrated from cosine similarity

### Grounding Guarantees

- Citations reference persisted requirement IDs
- Test cases trace to specific requirements
- All data scoped by user and conversation
- Schema constraints prevent cross-contamination

### Quick Reference for Debugging

| Symptom | Likely Cause | Investigation |
|---------|-------------|---------------|
| Zero requirements extracted | Pattern mismatch, empty document | Check `id_patterns.yaml`, document content |
| Low confidence scores | Semantic mismatch, stale embeddings | Review query, rebuild index |
| Missing citations | Requirements not embedded | Check `embeddings` table for conversation |
| Wrong classification | Lexicon gaps, LLM error | Review `automotive_types.yaml`, check logs |
| Test steps too generic | LLM fallback to templates | Check `llm_generated` flag, API errors |
