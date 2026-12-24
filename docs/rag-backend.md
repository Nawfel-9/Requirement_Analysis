# Technical notes

> [← README](../README.md)

How the backend works, for someone who wants to change it. The [report](https://nawfel-9.github.io/Requirement_Analysis/) explains the choices and the measurements.

```mermaid
flowchart LR
    doc["Document"] --> extraction["extraction.py<br/>lines with their place"]
    extraction --> detection["detection.py<br/>requirements, priority, type"]
    detection --> db[("PostgreSQL<br/>+ pgvector")]
    detection --> embeddings["embeddings.py"] --> db
    question["Question"] --> qa["routers/qa.py<br/>search, scoring, answer"]
    db --> qa
    db --> tests["routers/tests.py<br/>case_writer.py"]
```

| File in `api/app/` | Role |
|---|---|
| `config.py` | settings, from `.env` |
| `auth.py`, `dependencies.py` | who is asking, and does the conversation belong to them |
| `database.py`, `models.py` | connection and tables |
| `llm_client.py` | the three requests to Mistral: `generate`, `stream`, `embed` |
| `extraction.py`, `detection.py`, `embeddings.py` | from a document to requirements |
| `case_writer.py` | writes test cases, with the model or from templates |
| `routers/` | addresses of the API |

## Import of a document

`POST /ingest` answers immediately. `import_document` then works in the background, and sets `conversations.ready` when it is done, also after a failure.

1. **Reading.** PDF by line with its page, Word by paragraph, text and Markdown by line. It runs in a thread, so that a large file does not block the other users. There is no OCR.
2. **Finding requirements.** A line with an ID starts a requirement, and the following lines belong to it. The patterns of `assets/id_patterns.yaml` are tried in order, and the first match wins. A sentence with *shall*, *should*, *must* or *may* and no ID becomes `AUTO-0001`. If nothing is found, the model proposes a pattern.
3. **Sorting.** The first line with *shall*, *must*, *should* or *may* gives the priority. The keywords of `assets/automotive_types.yaml` give up to two types.
4. **Embeddings.** All the requirements of the document or none, because a requirement without an embedding would silently be missing from the results.

An ID that already exists in the conversation gets a suffix: `REQ-001-1`. A file that was already imported is refused.

The result is recorded in `ingestion_runs`:

| Status | Meaning |
|---|---|
| `success` | everything is saved |
| `partial` | the requirements are saved, but not their embeddings: `error_message` gives the reason, and `POST /index` tries again |
| `failed` | nothing is saved |

## Questions

`POST /qa` sends server-sent events: `citations`, then `chunk` for each piece of the answer, then `done`, or `error`.

1. **Search.** The question is turned into a vector and compared with **every** requirement of the conversation. The approximate index is avoided on purpose, because it loses most of the results on large documents. If some requirements have no embedding, the search uses words instead.
2. **Scoring.** The model gives each result a score from 0 to 1. Final confidence: 70% of this score and 30% of the confidence of the search. When the request fails, only the search counts.
3. **Answer.** The model receives the best results, the last 10 messages and the question. The question and the answer are saved in `chat_messages`.

| Field | Default | Role |
|---|---|---|
| `top_k` | 100 (the website asks for 5) | number of requirements given to the model |
| `use_reranking` | true | step 2. It takes twice `top_k` results from the search |
| `use_llm` | true | false gives only the citations |
| `min_confidence` | 0 | hides weak results |

The confidence of the search is `((similarity + 1) / 2) ^ 0.7`. It is *high* from 0.85 and *medium* from 0.65. A text without any relation to the question already gets 0.62, so a medium confidence proves nothing by itself.

## Test cases

`POST /generate-tests` completes each requirement up to `max_per_req` tests. It replaces the generated tests that nobody reviewed, and keeps those written by hand, approved or edited. When the model fails, templates are used, and `metadata.llm_generated` is false.

`POST /tests/{id}/regenerate` never uses a template: if the model fails, the test stays as it was. Editing an approved test sets it back to *pending*.

## Database

| Table | Content | Rules kept by the database |
|---|---|---|
| `conversations` | one project of a user | deleting it deletes everything below |
| `documents` | imported files, with their SHA-256 | |
| `requirements` | `req_id`, text, priority, types, places in the document | `req_id` is unique in a conversation |
| `embeddings` | one vector of 1,024 numbers per requirement | one per requirement and model |
| `test_cases` | steps, expected result, status, version | always linked to a requirement |
| `chat_messages` | questions and answers, with the citations | |
| `ingestion_runs` | result of each import | |

Every address that reads or changes data depends on `current_conversation` or `owned_conversation`, which check the owner. A conversation of another user gives the same 404 error as one that does not exist. A new address must use one of them.

## When something goes wrong

| Symptom | Where to look |
|---|---|
| No requirement found | `ingestion_runs.error_message`, then the patterns in `id_patterns.yaml`. A scanned PDF contains no text |
| Poor results, all with the same similarity of 0.5 | embeddings are missing: `POST /index` |
| Wrong type | keywords in `automotive_types.yaml` |
| Tests with general steps | templates were used: look for `Templates are used for` in the log of the API |
