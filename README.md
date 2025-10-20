# Local-First Requirements Engineering Platform

**Goal:**  
Build a **local-first AI platform** that can:
1. Read specification documents (PDF/DOCX)
2. Extract and structure requirements (REQ-xxx)
3. Index them for semantic search (RAG)
4. Answer questions with **verbatim citations**
5. Later: generate **test cases and traceability matrices** (Agent C)

---

## Architecture Overview

| Component | Role | Tech |
|------------|------|------|
| **Agent A** | Ingestion & Structuration (PDF/DOCX → REQs) | FastAPI + pypdf + python-docx |
| **Agent B** | RAG Q/A with citations | FAISS + Ollama + FastAPI |
| **Agent C** | Test generation & traceability *(later phase)* | FastAPI + n8n |
| **n8n** | Orchestration (batch ingestion / test gen) | n8n v1.115.3 |
| **Makerkit UI (later)** | SaaS front-end integration | Next.js + Supabase (planned) |

All components are containerized; data never leaves your machine.

---

## Directory Structure

```

requirement-analysis/
│
├─ ui/                       # Placeholder for future Makerkit integration
├─ api/
│   ├─ app/
│   │   ├─ routers/
│   │   │   ├─ ingest.py     # Agent A: read & normalize requirements
│   │   │   ├─ index.py      # Build FAISS vector index
│   │   │   └─ qa.py         # Agent B: RAG Q/A endpoint
│   │   ├─ config.py         # Environment config loader
│   │   └─ main.py           # FastAPI entry point
│   ├─ requirements.txt
│   └─ Dockerfile
│
├─ assets/
│   ├─ automotive_types.yaml # Automotive lexicon for classification
│   ├─ sample_requirements.pdf
│   ├─ reqs.jsonl            # Generated requirements database
│   ├─ indexes/              # FAISS indexes
│   ├─ inbox/ processed/ tmp/  # Used by n8n for batch flows
│
├─ module.yaml               # Metadata (paths, deps)
├─ docker-compose.yml         # API + Ollama (+ optional n8n)
├─ .env.example               # Template env vars
└─ README.md

````

---

## Setup & Run

### 1. Prerequisites
- **Docker Desktop** with GPU support (NVIDIA drivers installed)
- **Ollama** models downloaded:  

  ```bash
  docker exec -it $(docker ps -qf "name=ollama") bash -lc \
  "ollama pull nomic-embed-text && ollama pull llama3.1:8b"
  ```

### 2️. Environment variables

`.env.example`

```bash
MODEL=llama3.1:8b
EMBED_MODEL=nomic-embed-text
STORAGE_DIR=/data
LEXICON_FILE=automotive_types.yaml
```

### 3️. Run containers

```bash
docker compose up --build
```

Services:

* **API** → [http://localhost:8000](http://localhost:8000)
* **Ollama** → [http://localhost:11434](http://localhost:11434)
* **n8n** → [http://localhost:5678](http://localhost:5678)

---

## Current Features (Phase 0 → 3)

### Phase 0 – Environment & Scaffolding

* Minimal repo structure (`ui/`, `api/`, `assets/`, `module.yaml`)
* Docker Compose for FastAPI + Ollama containers
* Mounted `./assets` → `/data` inside containers

### Phase 1 – Agent A (Ingestion & Structuration)

* `/ingest` endpoint accepts PDF/DOCX upload
* Extracts lines (`pypdf` or `python-docx`)
* Detects requirements:

  * Lines starting with `REQ-xxx` or containing “shall / should / may”
  * Aggregates multi-line requirements
* Classifies type (`automotive_types.yaml`) and priority
* Saves to `/data/reqs.jsonl`

Example curl:

```powershell
curl -F "file=@assets\sample_requirements.pdf" http://localhost:8000/ingest
```

### Phase 2 – n8n Batch Automation

* Watch folder `/data/inbox`
* Read PDF/DOCX → call `POST /ingest`
* Move processed files to `/data/processed`
* (Future) trigger `/index` after each batch

### Phase 3 – Agent B (RAG Q/A)

* `/index` builds FAISS index from `reqs.jsonl`
* `/qa` performs semantic search + optional LLM answer
* Uses Ollama embedding and generation APIs
* Fixed “client closed” bug by keeping single `AsyncClient`
* Works on GPU or CPU fallback

Example PowerShell:

```powershell
Invoke-WebRequest `
  -Uri "http://localhost:8000/qa" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"query":"What are the HMI interface requirements?","top_k":3,"use_llm":true}'
```

---

## How It Works (under the hood)

### 1. Ingestion Flow

```
PDF/DOCX → extract_text() → detect_requirements()
→ classify_types() + guess_priority() → reqs.jsonl
```

### 2. Indexing Flow

```
reqs.jsonl → embedding(model=EMBED_MODEL)
→ FAISS.IndexFlatL2 → req_index.faiss
```

### 3. Q/A Flow

```
query → embed(query) → search(FAISS)
→ retrieve(top_k requirements)
→ (optional) LLM generate answer with context
```

---

## Dependencies

* **FastAPI** / **Uvicorn**
* **httpx** (Async HTTP client)
* **pypdf**, **python-docx**
* **faiss-cpu**
* **PyYAML**
* **Ollama** for local LLM & embedding models

---

## Assumptions & Known Limits

| Area           | Current Behavior            | Planned Improvement                |
| -------------- | --------------------------- | ---------------------------------- |
| PDF Extraction | Text-only; no OCR or tables | Add OCR + table support            |
| Lexicon        | Static YAML keywords        | ML classifier or re-ranker         |
| Index speed    | Sequential embeddings       | Batch mode + append-only           |
| QA citations   | Not yet implemented         | Add citations & confidence scores  |
| Error handling | Minimal                     | Graceful errors for missing models |
| UI             | None yet                    | Makerkit frontend integration      |

---

## What’s Next

### 🔹 Phase 4 – Citations & Confidence

* Add structured `citations[]` in `/qa` response → `{id, snippet, anchor}`
* Add normalized `confidence` score (from FAISS distance)
* PowerShell test and example output

### 🔹 Phase 5 – Agent C (Test Generation)

* Generate test cases (`TEST-xxx`) from requirements
* Build REQ ↔ TEST traceability matrix (Excel/JSON)
* Orchestrate batch generation via n8n

### 🔹 Phase 6 – Makerkit Integration

* Build UI (front-end Q/A chat with citations)
* Auth + API integration via Supabase
* Add dashboard for test plans and traceability

---

## Version Tags Recommended

| Version  | Includes                           | Status     |
| -------- | ---------------------------------- | ---------- |
| **v0.1** | Ingest + Index + QA (Agents A & B) | ✅ Done     |
| **v0.2** | Citations + Confidence scoring     | 🔜 Next    |
| **v0.3** | Agent C (Test generation + Matrix) | 🚧 Planned |
| **v0.4** | Makerkit UI integration            | 🚧 Planned |

---

## Quick Run Summary

```bash
# Ingest
curl -F "file=@assets/sample_requirements.pdf" http://localhost:8000/ingest

# Index
curl -X POST http://localhost:8000/index

# Query
curl -X POST http://localhost:8000/qa \
     -H "Content-Type: application/json" \
     -d '{"query":"What are the HMI interface requirements?","top_k":3,"use_llm":true}'
```

---

**Author:** EL KHAMKHOUMI Naoufal

**Version:** v0.1 (MVP – Agents A & B working)

**License:** Private / Internal Project
