# Database Schema

## Required Tables

### users

- `id` UUID primary key
- `email` unique, indexed
- `password_hash`
- `full_name`
- `role` enum: user, admin
- `is_active`
- `created_at`, `updated_at`

### documents

- `id` UUID primary key
- `owner_id` UUID foreign key to `users`, indexed
- `name`
- `mime_type`
- `file_size`
- `file_hash` for duplicate detection
- `storage_key`
- `status` enum: uploaded, processing, ready, failed
- `page_count`
- `error_message`
- `created_at`, `updated_at`

### document_chunks

- `id` UUID primary key
- `document_id` UUID foreign key to `documents`, cascading delete
- `chunk_index`
- `content`
- `page_number`
- `section_title`
- `token_count`
- `embedding` vector(n)
- `search_vector` TSVECTOR
- `created_at`

Indexes:

- document foreign key and chunk index.
- IVFFlat or HNSW vector index.
- GIN full-text index.

### conversations

- `id` UUID primary key
- `owner_id` UUID foreign key to `users`
- `title`
- `document_ids` or a normalized join table
- `created_at`, `updated_at`

### messages

- `id` UUID primary key
- `conversation_id` UUID foreign key to `conversations`, cascading delete
- `role` enum: user, assistant, system
- `content`
- `model`
- `token_usage`
- `latency_ms`
- `created_at`

### citations

- `id` UUID primary key
- `message_id` UUID foreign key to `messages`, cascading delete
- `document_id` UUID foreign key to `documents`
- `chunk_id` UUID foreign key to `document_chunks`
- `page_number`
- `excerpt`
- `confidence`

### document_permissions

- `document_id` UUID
- `user_id` UUID
- `permission` enum: view, edit, manage
- Composite primary key `(document_id, user_id)`

### processing_jobs

- `id` UUID primary key
- `document_id` UUID foreign key to `documents`
- `status`
- `attempt_count`
- `started_at`, `finished_at`
- `error_message`
- `created_at`, `updated_at`

### feedback

- `id` UUID primary key
- `message_id` UUID foreign key to `messages`, cascading delete
- `user_id` UUID foreign key to `users`
- `rating` enum: positive, negative
- `comment`
- `created_at`

## Integrity Rules

- Enable foreign key constraints and cascading deletes for child records.
- Never expose another user's document in a document or retrieval query.
- Store embeddings with a fixed dimension matching the configured provider.
- Keep document status and processing jobs consistent using transactions and retries.
