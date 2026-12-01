# Technology Selection

| Area | Selected Technology | Reason |
|---|---|---|
| Frontend framework | Next.js 15+, React 19+, TypeScript | App Router, SSR support, strong ecosystem |
| Styling | Tailwind CSS | Fast enterprise UI development and responsive design |
| Icons | Lucide React | Consistent, accessible icon set |
| Backend | Python 3.12+, FastAPI | Async APIs, OpenAPI generation, Pydantic integration |
| ORM | SQLAlchemy 2.x (async) | Typed data access and migration support |
| Database | PostgreSQL 16+ with pgvector | Relational metadata plus vector search |
| Cache/jobs | Redis | Response caching and production job queue |
| Document extraction | PyMuPDF, python-docx, openpyxl, python-pptx, pandas | Format-native extraction |
| OCR | PaddleOCR with Tesseract fallback | Scanned document support |
| Embeddings | OpenAI text-embedding-3-small initially | Stable managed embeddings |
| LLM | OpenAI initially | Streaming and structured responses |
| RAG | LangChain or direct modular implementation | Start with isolated retrieval interfaces |
| Authentication | JWT + Argon2/bcrypt | Stateless API authentication with secure password hashing |
| Storage | Local disk in development; S3/Azure Blob-ready abstraction | Portable document storage |
| Testing | Pytest, Vitest, RAGAS | Backend, frontend, and RAG evaluation |
| Deployment | Docker Compose, GitHub Actions | Reproducible local and CI/CD deployment |

## Compatibility and Dependency Rules

- Pin direct dependencies and generate lock files.
- Verify Python package compatibility with Python 3.12 before implementation.
- Use compatible SQLAlchemy, async PostgreSQL, pgvector, and Pydantic versions.
- Keep provider SDK dependencies isolated behind service interfaces.
- Use one package manager consistently in each application.
