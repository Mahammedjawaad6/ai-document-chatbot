# Technology Selection

| Area | Selected Technology | Reason |
|---|---|---|
| Frontend framework | Next.js 15+, React 19+, TypeScript | App Router, SSR support, strong ecosystem |
| Styling | Tailwind CSS | Fast enterprise UI development and responsive design |
| Icons | Lucide React | Consistent, accessible icon set |
| Backend | Python 3.12+, FastAPI | Async APIs, OpenAPI generation, Pydantic integration |
| Authentication | Supabase Auth | Managed password storage, access tokens, and refresh tokens |
| Database | Supabase PostgreSQL with PostgREST and RLS | Managed relational data with per-user row isolation |
| File storage | Private Supabase Storage bucket | Owner-scoped document uploads |
| Background processing | FastAPI BackgroundTasks (MVP) | Simple ingestion; move to a durable queue for production |
| Document extraction | PyMuPDF, python-docx, openpyxl, python-pptx, pandas | Format-native extraction |
| OCR | Tesseract through PyMuPDF rendering | Scanned PDF text extraction |
| LLM | Ollama (`qwen2.5:3b` by default) | Locally hosted source-grounded generation with token streaming |
| RAG | Direct modular implementation | Source-grounded retrieval without a framework dependency |
| Retrieval | BM25 with stop-word filtering and length normalization | NLP-based term retrieval without vectors or an embedding service |
| Testing | Pytest, Vitest, RAGAS | Backend, frontend, and RAG evaluation |
| Deployment | Docker Compose, GitHub Actions | Reproducible local and CI/CD deployment |

## Compatibility and Dependency Rules

- Pin direct dependencies and generate lock files.
- Verify Python package compatibility with Python 3.12 before implementation.
- Keep Supabase publishable configuration separate from secret/service-role keys.
- Keep provider SDK dependencies isolated behind service interfaces.
- Use one package manager consistently in each application.
