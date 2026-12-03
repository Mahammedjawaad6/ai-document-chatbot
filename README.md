# AI Document Chatbot

A full-stack, source-grounded AI document assistant with document ingestion, OCR, BM25 natural-language retrieval, citations, chat history, authentication, and an enterprise-style Next.js interface.

## GitHub Pages, CI/CD, and Render

GitHub Pages hosts the static Next.js frontend at `https://mahammedjawaad6.github.io/ai-document-chatbot/`. GitHub Actions exports the frontend with the correct project base path and publishes it after a successful push to `main`. The same workflow runs backend tests, frontend lint/build, Docker Compose validation, and image builds. A successful `main` push publishes the backend image to GitHub Container Registry (GHCR), triggers Render only after verification succeeds, and waits for the API health check. The Render hook and a healthy backend are required for the deployment job to pass.

GitHub Pages hosts only the static frontend. The FastAPI API is configured as a Render service, while Supabase provides authentication, PostgreSQL, and private document storage:

1. In repository **Settings > Pages**, set the source to **GitHub Actions**. If the workflow reports that no Pages site exists, either finish enabling Pages in this setting or add a fine-grained personal access token restricted to this repository with **Pages: write** as the `GH_PAGES_TOKEN` Actions secret. The token is only used to enable Pages when no site exists; never commit or share it.
2. Run [`infrastructure/database/supabase_schema.sql`](./infrastructure/database/supabase_schema.sql) in the Supabase SQL Editor once.
3. In Render, create a Blueprint from this repository and apply `render.yaml`.
4. Configure `OLLAMA_BASE_URL`, `OLLAMA_CHAT_MODEL`, and `LLM_API_KEY` in the Render API service. Use the base URL and exact model name supplied by your OpenAI-compatible provider. Store the provider key only as the Render `LLM_API_KEY` environment secret; do not put it in GitHub variables, source files, or chat. Local Ollama can keep using `LLM_API_KEY=ollama`; Docker Compose starts Ollama automatically. Prompts and retrieved document excerpts are sent to the configured model provider, which may charge for usage.
5. Add the API's Render URL as the `RENDER_SERVICE_URL` repository variable and the service's deploy-hook URL as the `RENDER_DEPLOY_HOOK` repository secret in GitHub Actions settings.
6. In GitHub Actions settings, allow workflows to write packages so CI can publish the backend image. Set that package public if direct pulls are needed.

The checked-in Render blueprint selects a free plan for initial smoke deployment. Free instances can sleep; Supabase retains app data and uploaded source files independently of the API container.

Supabase Auth stores and verifies account passwords. If email confirmation is enabled in Supabase Auth, new users must confirm their email before signing in. Row Level Security restricts profiles, documents, chunks, conversations, messages, citations, feedback, and Storage objects to the signed-in owner. The backend uses the publishable key and each user's Supabase access token; it does not need a Supabase secret/service-role key or database password. Never commit `.env`, secret keys, access tokens, or database passwords. Rotate the secret key that was previously shared in chat; it is not used by this application.

## Quick Start

1. Copy `.env.example` to `.env`. The Supabase URL and publishable key are public configuration; use the matching values for your project.
2. Run `infrastructure/database/supabase_schema.sql` in the Supabase SQL Editor if the schema has not been installed.
3. Start the frontend, API, and local Ollama models:

```powershell
docker compose up --build
```

The first start downloads the configured chat model. Document retrieval uses BM25 term-frequency/inverse-document-frequency ranking and does not download or store vector embeddings. If running the backend outside Docker, set `OLLAMA_BASE_URL=http://localhost:11434/v1` and make sure the configured chat model is installed in Ollama.

4. Open `http://localhost:3000`.
5. Backend API docs are available at `http://localhost:8000/docs`.

## Supported Files

PDF, DOCX, TXT, CSV, XLSX, and PPTX.

## API

- Authentication: `/api/auth/register`, `/api/auth/login`, `/api/auth/refresh`, `/api/auth/me`
- Documents: `/api/documents`
- Chat: `/api/chat`, `/api/chat/stream`, `/api/conversations`
- AI: `/api/ai/summarize`, `/api/ai/compare-documents`, `/api/ai/search`

## Development

Backend:

```powershell
cd backend
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Tests:

```powershell
cd backend
pytest
cd ../frontend
npm.cmd run lint
npm.cmd run build
```

Supabase schema:

Run `infrastructure/database/supabase_schema.sql` in the SQL Editor for the Supabase project. It creates the application tables, owner-scoped RLS policies, and a private `documents` Storage bucket.

Docker:

```powershell
docker compose up --build
```

## Docker Hub deployment to a VPS

The Compose file builds and tags the application images as `mahammedjawaad6/aichatbot:backend` and `mahammedjawaad6/aichatbot:frontend`.

1. Keep `NEXT_PUBLIC_API_URL` empty when using this Compose stack. The frontend proxies `/api` requests to the backend over the private Compose network. Set it to an absolute API URL only when hosting the frontend separately.
2. Authenticate to Docker Hub using the Docker CLI's secure login flow.
3. Build and publish the images:

```powershell
docker compose build backend frontend
docker compose push backend frontend
```

On the VPS, provide the Compose file and a configured `.env`, then pull and start the services. The Supabase schema must already be installed:

```powershell
docker compose pull backend frontend
docker compose up -d --no-build
```

The VPS must have Docker Compose installed. Publish the frontend on port 3000 behind HTTPS; the backend is available to the frontend over the private Compose network, with its host port bound to localhost for local API docs. PostgreSQL and document storage are managed by Supabase.
