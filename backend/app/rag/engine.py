import json
import math
import re
from uuid import UUID
from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.embeddings.provider import OpenAIEmbeddingProvider
from app.models.entities import Document, DocumentChunk, DocumentStatus, User

settings = get_settings()
NOT_FOUND = "I could not find sufficient information in the uploaded documents to answer this question."


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    size = min(len(left), len(right))
    dot = sum(left[index] * right[index] for index in range(size))
    left_norm = math.sqrt(sum(value * value for value in left[:size]))
    right_norm = math.sqrt(sum(value * value for value in right[:size]))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


class RagEngine:
    def __init__(self) -> None:
        self.embeddings = OpenAIEmbeddingProvider()
        self.client = AsyncOpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None

    async def retrieve(
        self,
        session: AsyncSession,
        user: User,
        query: str,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
    ) -> list[tuple[DocumentChunk, Document, float]]:
        statement = (
            select(DocumentChunk, Document)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(Document.owner_id == user.id, Document.status == DocumentStatus.READY)
        )
        if document_ids:
            statement = statement.where(Document.id.in_([UUID(document_id) for document_id in document_ids]))
        chunks = (await session.execute(statement)).all()
        query_embedding = await self.embeddings.embed(query)
        query_terms = set(re.findall(r"[A-Za-z0-9]+", query.lower()))
        ranked = []
        for chunk, document in chunks:
            semantic = 0.0
            if chunk.embedding_json:
                semantic = cosine_similarity(query_embedding, json.loads(chunk.embedding_json))
            keywords = set(re.findall(r"[A-Za-z0-9]+", chunk.content.lower()))
            lexical = len(query_terms.intersection(keywords)) / max(1, len(query_terms))
            score = 0.75 * semantic + 0.25 * lexical
            ranked.append((chunk, document, score))
        ranked.sort(key=lambda item: item[2], reverse=True)
        return ranked[: top_k or settings.top_k]

    async def answer(
        self,
        session: AsyncSession,
        user: User,
        query: str,
        document_ids: list[str] | None = None,
    ) -> tuple[str, list[dict]]:
        retrieved = await self.retrieve(session, user, query, document_ids)
        useful = [item for item in retrieved if item[2] >= 0.05]
        if not useful:
            return NOT_FOUND, []

        citations = [
            {
                "document_id": str(document.id),
                "document_name": document.name,
                "chunk_id": str(chunk.id),
                "page_number": chunk.page_number,
                "excerpt": chunk.content[:500],
                "confidence": round(score, 4),
            }
            for chunk, document, score in useful
        ]
        context = "\n\n".join(
            f"[{document.name}, page {chunk.page_number or 'unknown'}]\n{chunk.content}"
            for chunk, document, _ in useful[:6]
        )
        if self.client is None:
            answer = (
                "Based only on the uploaded documents:\n\n"
                + "\n\n".join(
                    f"• {chunk.content[:700].strip()}"
                    for chunk, _, _ in useful[:3]
                )
            )
            return answer, citations

        prompt = (
            "Answer only using the supplied document context. "
            "If the context is insufficient, respond exactly with: "
            f'"{NOT_FOUND}"\n\n'
            "Never invent citations or facts. Cite document names and page numbers from the context.\n\n"
            f"CONTEXT:\n{context}\n\nQUESTION:\n{query}"
        )
        response = await self.client.chat.completions.create(
            model=settings.openai_chat_model,
            messages=[
                {"role": "system", "content": "You are a precise document-grounded assistant."},
                {"role": "user", "content": prompt},
            ],
            temperature=0,
        )
        answer = response.choices[0].message.content or NOT_FOUND
        return answer, citations
