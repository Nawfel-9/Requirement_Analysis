# Requirements Engineering Platform

A local-first AI platform that ingests requirements specification documents, indexes them using vector embeddings, enables semantic Q&A, and generates test cases with full traceability.

> 📘 **For detailed technical documentation** on how the RAG backend works (data flow, database schema, retrieval mechanics, and traceability guarantees), see **[docs/rag-backend.md](docs/rag-backend.md)**.

## Features

- **Document Ingestion**: Upload PDF/DOCX/TXT/MD files to extract requirements automatically
- **Smart ID Detection**: Configurable regex patterns + LLM fallback for requirement ID extraction
- **Semantic Search**: RAG-based Q&A using pgvector similarity search with LLM re-ranking
- **Multi-Domain Classification**: Keyword lexicon or LLM-based requirement categorization
- **Test Case Generation**: LLM-powered test creation with domain-specific guidance
- **Interactive Review**: Approve/reject/edit workflow for test cases with versioning
- **Traceability**: Full REQ → TEST mapping with CSV export capabilities

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Next.js UI    │────▶│  FastAPI API    │────▶│    Supabase     │
│   (MakerKit)    │     │   (RAG Engine)  │     │  (PostgreSQL +  │
└─────────────────┘     └────────┬────────┘     │    pgvector)    │
                                 │              └─────────────────┘
                                 ▼
                        ┌─────────────────┐
                        │   Mistral AI    │
                        │  (Embeddings &  │
                        │   Generation)   │
                        └─────────────────┘
```

## Tech Stack

| Layer | Technology |
|-------|------------|
| **Backend** | FastAPI, SQLAlchemy 2.0, asyncpg, Pydantic |
| **Database** | Supabase PostgreSQL with pgvector (HNSW index) |
| **LLM** | Mistral AI (`mistral-embed` + `mistral-small-latest`) |
| **Frontend** | Next.js 15 (App Router), MakerKit, TailwindCSS |
| **Auth** | Supabase Auth with JWT validation |

## Documentation

| Document | Description |
|----------|-------------|
| **[README.md](README.md)** (this file) | Setup, configuration, and quick start guide |
| **[docs/rag-backend.md](docs/rag-backend.md)** | RAG pipeline architecture, database schema, retrieval mechanics |
| **[INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md)** | Frontend-backend integration details |
| **[CLOUD_SUPABASE_SETUP.md](CLOUD_SUPABASE_SETUP.md)** | Supabase cloud deployment guide |

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+ and pnpm
- Supabase account (cloud)
- Mistral AI API key

### Backend Setup

```bash
# Create and activate environment
cd api
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp ../.env.example ../.env
# Edit .env with your credentials

# Run API
uvicorn app.main:app --reload --port 8000
```

### Frontend Setup

```bash
cd makerkit-ui

# Install dependencies
pnpm install

# Configure environment
cp apps/web/.env.example apps/web/.env.local
# Edit .env.local with your Supabase credentials

# Run development server
pnpm dev
```

### Database Setup

1. Create a Supabase project at [supabase.com](https://supabase.com)
2. Enable the `vector` extension in SQL Editor:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
3. Run migrations from `api/migrations/` in order

## Environment Variables

### Backend (.env)

```bash
# Mistral AI
MISTRAL_API_KEY=your_api_key
MISTRAL_MODEL=mistral-small-latest

# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_JWT_SECRET=your_jwt_secret
SUPABASE_DB_HOST=db.your-project.supabase.co
SUPABASE_DB_PORT=5432
SUPABASE_DB_NAME=postgres
SUPABASE_DB_USER=postgres
SUPABASE_DB_PASSWORD=your_password

# Optional
ENABLE_MLFLOW=false
CORS_ORIGINS=http://localhost:3000
```

### Frontend (apps/web/.env.local)

```bash
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your_anon_key
```

## Project Structure

```
.
├── api/                    # FastAPI backend
│   ├── app/
│   │   ├── routers/       # API endpoints
│   │   ├── parsers/       # Document parsing
│   │   ├── models.py      # SQLAlchemy ORM
│   │   └── main.py        # App entrypoint
│   ├── migrations/        # SQL migrations
│   └── tests/             # Integration tests
├── assets/                 # Configuration files
│   ├── automotive_types.yaml
│   └── id_patterns.yaml
├── makerkit-ui/           # Next.js frontend
│   ├── apps/web/          # Main web application
│   └── packages/          # Shared packages
└── docker-compose.yml     # Docker services
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/ingest` | POST | Upload and process documents (async) |
| `/index` | POST | Build/rebuild vector embeddings |
| `/qa` | POST | Semantic Q&A with streaming (SSE) |
| `/qa/requirements` | GET | List all requirements for a conversation |
| `/tests` | GET/POST/PUT/DELETE | Test case CRUD operations |
| `/generate-tests` | POST | Generate test cases from requirements |
| `/generate-tests/coverage` | GET | Get test coverage report |
| `/conversations` | GET/POST/DELETE | Conversation management |
| `/health` | GET | Health check with DB status |
| `/config` | GET | Non-sensitive configuration |

> 📘 For detailed explanation of how these endpoints interact with the RAG pipeline, see [docs/rag-backend.md](docs/rag-backend.md).

## Configuration Files

| File | Purpose |
|------|---------|
| `assets/id_patterns.yaml` | Regex patterns for requirement ID detection |
| `assets/automotive_types.yaml` | Keyword lexicon for requirement classification |

## Running Tests

```bash
cd api
pytest tests/ -v
```

## Docker Deployment

```bash
docker-compose up -d
```

## Further Reading

- **[RAG Backend Architecture](docs/rag-backend.md)**: Deep dive into the ingestion pipeline, database schema, vector search mechanics, and traceability guarantees
- **[Integration Guide](INTEGRATION_GUIDE.md)**: How the frontend communicates with the backend

## License

Private / Internal Project

## Author

EL KHAMKHOUMI Naoufal
