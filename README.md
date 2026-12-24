# ReqAI

Extracts requirements from documents, answers questions about them with citations, and generates test cases linked to each requirement.

**[Read the project report](https://nawfel-9.github.io/Requirement_Analysis/)** · [Lire le rapport en français](https://nawfel-9.github.io/Requirement_Analysis/fr/)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/preview-dark.png">
  <img src="docs/preview-light.png" alt="A document becomes a list of requirements, used to answer a question with citations and to write a test case">
</picture>

| Step | How it works |
|---|---|
| Find | Patterns recognize IDs such as `REQ-001`, `FSR-1.2` or `3.1.1`. Sentences with *shall*, *should*, *must* or *may* are kept when the document has no IDs. If nothing is found, a language model looks for the pattern. |
| Classify | Keywords sort requirements into 12 automotive types, such as functional safety or diagnostics. Others are functional. |
| Answer | The question is compared with every requirement (pgvector), a model ranks the results, and the answer cites the IDs. |
| Test | A model writes test cases. If it fails, templates are used. Each one is approved, edited or rejected by a person. |

Every requirement keeps the page, paragraph or line where it was found.

**Your documents leave your computer.** Their text is sent to Mistral AI and stored in your Supabase database. Do not upload confidential documents without permission.

## Quick start

You need Python 3.11, Node.js 18.18 or newer, pnpm, a [Supabase](https://supabase.com) project and a [Mistral AI](https://console.mistral.ai) key.

1. **Database.** In the SQL editor of Supabase, run the three files of `api/migrations/` in order.

2. **API**, on port 8000:

   ```bash
   git clone https://github.com/Nawfel-9/Requirement_Analysis
   cd Requirement_Analysis
   cp .env.example .env            # then fill in the Mistral and Supabase values
   cd api
   python -m venv venv
   source venv/bin/activate        # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   uvicorn app.main:app --port 8000
   ```

   Or, with Docker: `docker compose up api`.

3. **Website**, on port 3000:

   ```bash
   cd makerkit-ui
   pnpm install
   cp apps/web/.env.example apps/web/.env.local   # then fill in the Supabase values
   pnpm dev
   ```

## Tests

```bash
cd api
pytest
```

The tests need no key and no network: a small stand-in replaces the language model. Search by meaning needs PostgreSQL with pgvector. To test it too, set `TEST_DATABASE_URL` to an **empty** database, because the tests erase its content:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://user:password@localhost/empty_db pytest
```

## Limits

- The quality of the answers and of the generated tests has not been measured.
- Generating the tests again deletes the approved ones, except those written by hand.
- A sentence that mentions another ID ("as stated in REQ-001") is taken for a new requirement.
- Scanned PDFs are not read, and complex tables may be read badly.
- The patterns and keywords are in English. They can be changed in `assets/`.

## Structure

| Path | Content |
|---|---|
| `api/app/routers/` | import, search, answers, test cases |
| `api/migrations/` | database schema |
| `assets/` | ID patterns and keywords |
| `makerkit-ui/apps/web/` | website (Next.js) |
| `docs/` | source of the report, [technical notes](docs/rag-backend.md), [original report in French](docs/report.pdf) |

The API describes its own endpoints at `http://localhost:8000/docs`.

## Credits

Written by [Naoufal El Khamkhoumi](https://github.com/Nawfel-9) ([naoufal.elkhamkhoumi@gmail.com](mailto:naoufal.elkhamkhoumi@gmail.com)), supervised by Prof. I. Hassani and Prof. T. Masrour.

The website is built on [MakerKit Lite](https://github.com/makerkit/nextjs-saas-starter-kit-lite), under the [MIT license](makerkit-ui/LICENSE).
