# Requirements Engineering Platform

A local-first AI platform that ingests requirements specification documents, indexes them using vector embeddings, enables semantic Q&A, and generates test cases with traceability.

## Features

- **Document Ingestion**: Upload PDF/DOCX files to extract requirements
- **Semantic Search**: RAG-based Q&A using pgvector similarity search
- **Test Case Generation**: Automated test case creation from requirements
- **Interactive Review**: Approve/reject workflow for test cases
- **Traceability**: Full REQ → TEST mapping with export capabilities

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Next.js UI    │────▶│  FastAPI API    │────▶│    Supabase     │
│   (MakerKit)    │     │                 │     │  (PostgreSQL)   │
└─────────────────┘     └────────┬────────┘     └─────────────────┘
                                 │
                                 ▼
                        ┌─────────────────┐
                        │   Mistral AI    │
                        │  (Embeddings &  │
                        │   Generation)   │
                        └─────────────────┘
```

## Tech Stack

- **Backend**: FastAPI, SQLAlchemy, asyncpg
- **Database**: Supabase PostgreSQL with pgvector
- **LLM**: Mistral AI (embeddings + generation)
- **Frontend**: Next.js 14 (App Router), MakerKit, TailwindCSS
- **Auth**: Supabase Auth with JWT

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
| `/ingest` | POST | Upload and process documents |
| `/index` | POST | Build/rebuild embeddings |
| `/qa` | POST | Ask questions (SSE streaming) |
| `/tests` | GET/POST/PUT/DELETE | Test case management |
| `/generate-tests` | POST | Generate test cases |
| `/conversations` | GET/POST/DELETE | Conversation management |

## Running Tests

```bash
cd api
pytest tests/ -v
```

## Docker Deployment

```bash
docker-compose up -d
```

## License

Private / Internal Project

## Author

EL KHAMKHOUMI Naoufal
