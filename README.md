# Local-First Requirements Engineering Platform

**Goal:**  
Build a **local-first AI platform** that can:
# Local-First Requirements Engineering Platform

Progress log for a plug-and-play AI assistant that ingests specs, indexes requirements, and answers questions locally.

---

## Snapshot (Nov 2025)
- ✅ Core FastAPI service with ingestion, indexing, and QA endpoints.
- ✅ Local Ollama stack wired through Docker Compose (models configurable via `.env`).
- ✅ n8n workflow runner shares the same assets volume for batch jobs.
- ✅ MLflow server + DVC metadata logging added for reproducible experiments.
- 🚧 Makerkit UI scaffolded (Next.js monorepo) but not yet integrated with the API.

---

## Milestone Timeline

**Phase 0 – Scaffolding**
- Repository layout locked (`api/`, `assets/`, `makerkit-ui/`).
- Docker Compose spins up API, Ollama, n8n, and MLflow with shared volumes.
- `.env.example` now documents every required knob for zero-guess bootstrapping.

**Phase 1 – Agent A (Ingestion)**
- `/ingest` accepts PDF/DOCX uploads, extracts paragraphs via `pypdf`/`python-docx`.
- Requirement IDs detected through `assets/id_patterns.yaml` plus modal heuristics.
- Requirements are classified (lexicon-driven) and appended to session-scoped `reqs.jsonl`.
- New `session.py` guarantees isolated storage per session/conversation.

**Phase 2 – Automation Hooks**
- n8n mounts `/data` to orchestrate batch ingestion from `assets/inbox` → `processed`.
- DVC pointers (`reqs.jsonl.dvc`, `tests.jsonl.dvc`) keep large artifacts out of Git.

**Phase 3 – Agent B (RAG QA)**
- `/index` builds FAISS embeddings using the configured Ollama embed model.
- `/qa` performs semantic retrieval and optional LLM answer generation.
- Async HTTP client reuse fixed the “client closed” regression under load.

**Phase 3.5 – MLOps Telemetry**
- `api/app/mlops.py` logs each ingestion run to MLflow, attaching DVC hashes for traceability.
- `api/requirements.txt` includes `mlflow==2.14.0`; compose file exposes the UI at `:5000`.

---

## Component Status

| Component      | Status | Notes |
|----------------|--------|-------|
| FastAPI API    | ✅ Stable | Endpoints: `/ingest`, `/index`, `/qa`, `/tests` (WIP) |
| Assets store   | ✅ Stable | Mounted into containers; sessions tracked under `/data/sessions` |
| DVC tracking   | ✅ Stable | JSONL datasets referenced via `.dvc` files; raw data ignored |
| MLflow server  | ✅ Stable | Optional via compose; ingestion runs auto-logged |
| n8n workflows  | ⚙️ In progress | Basic folder automation in place, more recipes TBD |
| Makerkit UI    | 🚧 Planned | Next.js repo checked in, awaiting API wiring |

---

## Upcoming Focus
1. **Phase 4:** Return citations + confidence in the QA responses.
2. **Phase 5:** Agent C for test generation / traceability matrix (leveraging MLflow runs).
3. **Phase 6:** Connect Makerkit UI to the API and Supabase auth for a hosted experience.

---

## Quick Links
- `.env.example` → copy to `.env` for local runs (controls MLflow/DVC toggles).
- `docker-compose.yml` → single command to boot API + Ollama + n8n + MLflow.
- `assets/` → live data volume; `.dvc` files capture hashes for reproducibility.
- `makerkit-ui/` → future Next.js front-end (plug-and-play but currently dormant).

---

**Owner:** EL KHAMKHOUMI Naoufal  
**Current tag:** v0.1 (Agents A & B ship)  
**Next target:** v0.2 (Citations + telemetry polish)
**Author:** EL KHAMKHOUMI Naoufal

**Version:** v0.1 (MVP – Agents A & B working)

**License:** Private / Internal Project
