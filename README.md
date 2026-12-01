# AI Document Chatbot

A full-stack, source-grounded AI document assistant with document ingestion, OCR, embeddings, hybrid retrieval, citations, chat history, authentication, and an enterprise-style Next.js interface.

## GitHub CI/CD and Render

The GitHub Actions workflow runs backend integration tests against PostgreSQL, frontend lint/build, Docker Compose validation, and image builds on pull requests and pushes. A successful push to `main` publishes backend/frontend images to GitHub Container Registry (GHCR). If a `RENDER_DEPLOY_HOOK` repository secret is configured, the workflow triggers the Render deployment only after verification and image publication succeed.

To connect deployment:

1. Create a public GitHub repository named `ai-document-chatbot` and push this project to its `main` branch.
2. In Render, create a Blueprint from that repository and apply `render.yaml`.
3. Configure the `OPENAI_API_KEY` environment variable in the Render API service if hosted LLM answers are required.
4. Add the API service's deploy hook in the GitHub repository as the Actions secret `RENDER_DEPLOY_HOOK`.
5. In GitHub Actions settings, allow workflows to write packages so CI can publish public GHCR images. Set package visibility to public if direct pulls are required.

The checked-in Render blueprint selects free plans for initial smoke deployment. Free instances can sleep and have resource/data-retention limitations; the API currently stores uploaded source files on the container filesystem. Use durable object storage or a persistent disk and a persistent managed PostgreSQL plan before relying on this for production documents. GitHub Actions validates the app against a disposable PostgreSQL service; GitHub itself is not a persistent host for the running API or database. Render free PostgreSQL availability and retention can change; verify current plan terms before provisioning.

Never commit `.env`, API keys, access tokens, or database passwords. Configure production credentials in Render's environment settings and GitHub Actions secrets only.

## Quick Start

1. Copy `.env.example` to `.env` and set `SECRET_KEY`.
2. Optionally set `OPENAI_API_KEY`; without it, the backend uses a local deterministic embedding and extractive context answer.
3. Start all services:

```powershell
docker compose up --build
```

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

Database migrations:

```powershell
cd backend
alembic upgrade head
alembic revision --autogenerate -m "describe change"
```

Docker:

```powershell
docker compose up --build
```
