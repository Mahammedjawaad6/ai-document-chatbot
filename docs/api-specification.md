# API Specification

## Authentication

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/auth/register` | Register a local account |
| POST | `/api/auth/login` | Exchange credentials for tokens |
| POST | `/api/auth/refresh` | Rotate refresh token and return access token |
| GET | `/api/auth/me` | Return the authenticated user |

## Documents

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/documents/upload` | Upload multipart document data |
| GET | `/api/documents` | List permitted documents |
| GET | `/api/documents/{document_id}` | Get document details |
| DELETE | `/api/documents/{document_id}` | Delete owned/permitted document |
| GET | `/api/documents/{document_id}/status` | Read ingestion status |

Supported formats: PDF, DOCX, TXT, CSV, XLSX, and PPTX.

The upload endpoint must return `202 Accepted` for asynchronous processing and include a document ID and processing job ID. Validation failures return `422`; unsupported or oversized files return `400` or `413`.

## Conversations and Chat

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/chat` | Generate a non-streaming answer |
| POST | `/api/chat/stream` | Generate an SSE answer |
| GET | `/api/conversations` | List conversations |
| GET | `/api/conversations/{conversation_id}` | Read conversation and messages |
| DELETE | `/api/conversations/{conversation_id}` | Delete a conversation |

Chat requests include `conversation_id` if applicable, `document_ids`, and `message`. Responses include the answer, citations, and trace metadata.

SSE events should distinguish start, token, citation, completion, and error states.

## AI

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/ai/summarize` | Summarize selected document content |
| POST | `/api/ai/compare-documents` | Compare selected documents |
| POST | `/api/ai/search` | Search relevant document passages |

## Feedback

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/feedback` | Submit message feedback |

## Cross-cutting Requirements

- OpenAPI 3 schemas for all requests and responses.
- Bearer authentication except registration and login.
- Consistent JSON error shape.
- Pydantic validation and HTTP status semantics.
- Request ID response header.
- Rate limiting by user/IP.
- Pagination and filtering for list endpoints.
- Server-side authorization independent of frontend route protection.
