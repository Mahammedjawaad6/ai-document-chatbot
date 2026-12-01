# AI Document Chatbot Architecture

## 1. Architecture Overview

The application uses a monorepo with independently deployable Next.js frontend and FastAPI backend services.

```text
Browser
  -> Next.js (UI, route protection, API client)
  -> FastAPI (auth, authorization, documents, chat)
       -> PostgreSQL + pgvector
       -> Redis (cache and jobs)
       -> Document processing workers
       -> Embedding provider
       -> LLM provider
       -> Object or local document storage
```

## 2. Core Components

### Frontend

- Next.js App Router, React, and TypeScript.
- Tailwind CSS and accessible reusable components.
- Server-side route protection and client-side session handling.
- REST and Server-Sent Events API clients.
- Upload state, document library, chat streams, citations, themes, and settings.

### Backend

- FastAPI application with versioned route modules.
- Pydantic request and response schemas.
- SQLAlchemy asynchronous ORM.
- JWT access and refresh tokens.
- Role and document-permission authorization.
- Structured JSON logging and centralized exception handling.

### Document Ingestion

1. Validate extension, MIME type, size, and duplicate hash.
2. Store the original file.
3. Create a processing job and document record.
4. Extract text and tables by format.
5. Detect scanned PDF content and run OCR only when needed.
6. Normalize whitespace and redact prompt-injection instructions.
7. Create overlapping chunks with document and page metadata.
8. Generate embeddings.
9. Persist chunks and embeddings atomically.
10. Mark the document as ready or failed.

### RAG Pipeline

1. Normalize the user query.
2. Embed the query.
3. Retrieve candidate chunks by semantic vector search and PostgreSQL full-text search.
4. Apply owner and document-permission filters.
5. Merge and rerank candidates.
6. Construct a context window with token limits.
7. Call the configured LLM provider with a strict source-grounded prompt.
8. Stream the answer and independent citation references.

## 3. Security Boundaries

- Password hashes use Argon2 or bcrypt.
- Access tokens are short-lived; refresh tokens are rotated.
- Every document query includes an ownership/permission filter.
- Upload paths are server-generated and never expose API storage keys.
- Uploaded content is untrusted data and cannot override system instructions.
- API keys remain in backend environment variables.
- CORS, rate limits, payload limits, SQLAlchemy parameterization, and safe errors are enforced.

## 4. Processing Model

The MVP may execute ingestion through FastAPI background tasks. Production deployment should move jobs to a Redis-backed worker queue such as Celery or an equivalent broker-backed worker. The worker contract remains identical so this boundary is replaceable.

## 5. Provider Abstraction

Both LLM and embedding services use provider interfaces. OpenAI is the initial implementation, with Gemini and additional providers behind the same interface. The application must support provider/model configuration through environment variables.

## 6. Observability

- Request IDs and correlation IDs.
- Structured application and ingestion logs.
- Processing durations and failure reasons.
- Retrieval and generation metrics.
- Optional OpenTelemetry export.
- RAGAS evaluation reports generated outside request-critical paths.
