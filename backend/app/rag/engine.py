import math
import re
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from openai import AsyncOpenAI

from app.core.config import get_settings
from app.core.security import AuthenticatedUser
from app.core.supabase import supabase

settings = get_settings()
NOT_FOUND = "I could not find sufficient information in the uploaded documents to answer this question."

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "for", "from", "had", "has", "have",
    "he", "her", "hers", "him", "his", "how", "i", "if", "in", "into", "is",
    "it", "its", "may", "might", "more", "most", "must", "of", "on", "or",
    "our", "ours", "she", "should", "so", "than", "that", "the", "their",
    "theirs", "them", "there", "these", "they", "this", "those", "to", "was",
    "were", "what", "when", "where", "which", "who", "why", "will", "with",
    "would", "you", "your", "yours",
}


def tokenize(text: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE)
        if token not in STOP_WORDS
    ]


def bm25_scores(query: str, documents: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    query_terms = tokenize(query)
    document_terms = [tokenize(document) for document in documents]
    if not query_terms or not document_terms:
        return [0.0] * len(documents)

    document_frequencies: dict[str, int] = {}
    for terms in document_terms:
        for term in set(terms):
            document_frequencies[term] = document_frequencies.get(term, 0) + 1

    average_length = sum(map(len, document_terms)) / len(document_terms)
    scores: list[float] = []
    for terms in document_terms:
        frequencies: dict[str, int] = {}
        for term in terms:
            frequencies[term] = frequencies.get(term, 0) + 1

        score = 0.0
        for term in query_terms:
            frequency = frequencies.get(term, 0)
            if not frequency:
                continue
            document_frequency = document_frequencies[term]
            inverse_document_frequency = math.log(
                1 + (len(document_terms) - document_frequency + 0.5)
                / (document_frequency + 0.5)
            )
            length_normalization = 1 - b + b * len(terms) / max(average_length, 1)
            score += inverse_document_frequency * (
                frequency * (k1 + 1) / (frequency + k1 * length_normalization)
            )
        scores.append(score)
    return scores


class RagEngine:
    def __init__(self) -> None:
        self.client = AsyncOpenAI(
            base_url=settings.ollama_base_url,
            api_key=settings.llm_api_key,
        )

    async def retrieve(
        self,
        user: AuthenticatedUser,
        query: str,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
    ) -> list[tuple[dict[str, Any], dict[str, Any], float]]:
        filters = {
            "select": "id,name,status",
            "owner_id": f"eq.{user.id}",
            "status": "eq.ready",
        }
        if document_ids:
            filters["id"] = f"in.({','.join(str(UUID(item)) for item in document_ids)})"
        documents = await supabase.select("documents", user.access_token, filters)
        if not documents:
            return []

        by_id = {document["id"]: document for document in documents}
        chunk_ids = ",".join(by_id)
        chunks = await supabase.select(
            "document_chunks",
            user.access_token,
            {
                "select": "id,document_id,content,page_number",
                "document_id": f"in.({chunk_ids})",
            },
        )
        raw_scores = bm25_scores(query, [chunk["content"] for chunk in chunks])
        maximum_score = max(raw_scores, default=0.0)
        ranked: list[tuple[dict[str, Any], dict[str, Any], float]] = []
        for chunk, raw_score in zip(chunks, raw_scores):
            document = by_id.get(chunk["document_id"])
            if document is None:
                continue
            normalized_score = raw_score / maximum_score if maximum_score else 0.0
            ranked.append((chunk, document, normalized_score))
        ranked.sort(key=lambda item: item[2], reverse=True)
        return ranked[: top_k or settings.top_k]

    async def answer(
        self,
        user: AuthenticatedUser,
        query: str,
        document_ids: list[str] | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        citations, tokens = await self.stream_answer(user, query, document_ids)
        answer = "".join([token async for token in tokens])
        return answer or NOT_FOUND, citations

    async def stream_answer(
        self,
        user: AuthenticatedUser,
        query: str,
        document_ids: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], AsyncIterator[str]]:
        retrieved = await self.retrieve(user, query, document_ids)
        useful = [item for item in retrieved if item[2] >= 0.05]
        if not useful:
            return [], self._stream_text(NOT_FOUND)

        citations = [
            {
                "document_id": str(document["id"]),
                "document_name": document["name"],
                "chunk_id": str(chunk["id"]),
                "page_number": chunk.get("page_number"),
                "excerpt": chunk["content"][:500],
                "confidence": round(score, 4),
            }
            for chunk, document, score in useful
        ]
        context = "\n\n".join(
            f"[{document['name']}, page {chunk.get('page_number') or 'unknown'}]\n{chunk['content']}"
            for chunk, document, _ in useful[:6]
        )
        prompt = (
            "Answer only using the supplied document context. "
            "If the context is insufficient, respond exactly with: "
            f'"{NOT_FOUND}"\n\n'
            "Never invent citations or facts. Cite document names and page numbers from the context.\n\n"
            f"CONTEXT:\n{context}\n\nQUESTION:\n{query}"
        )
        client = self.client

        async def tokens() -> AsyncIterator[str]:
            response = await client.chat.completions.create(
                model=settings.ollama_chat_model,
                messages=[
                    {"role": "system", "content": "You are a precise document-grounded assistant."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0,
                stream=True,
            )
            async for chunk in response:
                if not chunk.choices:
                    continue
                content = chunk.choices[0].delta.content
                if content:
                    yield content

        return citations, tokens()

    @staticmethod
    async def _stream_text(text: str) -> AsyncIterator[str]:
        for match in re.finditer(r"\S+\s*", text):
            yield match.group(0)
