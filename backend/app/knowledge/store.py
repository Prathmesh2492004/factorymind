"""Knowledge base: indexing markdown files into pgvector, and hybrid search.

Search combines two rankings with Reciprocal Rank Fusion (RRF):
  - semantic: cosine similarity on bge-small embeddings (finds "fan broken" for "cooling failure")
  - keyword:  Postgres full-text search (finds exact part numbers like FM-B-6309)
RRF score = sum over rankings of 1 / (60 + rank). Robust, no score normalisation needed.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import asyncpg

from .chunking import CHUNKER_VERSION, chunk_markdown, parse_front_matter
from .embeddings import embed_passages, embed_query

log = logging.getLogger("knowledge")

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
RRF_K = 60
CANDIDATES = 20


class KnowledgeBase:
    def __init__(self, pool: asyncpg.Pool, folder: Path = KNOWLEDGE_DIR) -> None:
        self.pool = pool
        self.folder = folder
        self.state = "starting"       # starting | indexing | ready | error
        self.error: str | None = None

    # ---------- indexing ----------
    async def sync_folder_in_background(self) -> None:
        try:
            await self.sync_folder()
        except Exception as exc:  # keep the API up even if the model download fails
            log.exception("knowledge indexing failed")
            self.state, self.error = "error", str(exc)

    async def sync_folder(self) -> dict:
        self.state = "indexing"
        summary = {"indexed": [], "unchanged": [], "removed": []}
        files = sorted(self.folder.glob("*.md"))
        existing = {r["slug"]: r["content_hash"] for r in await self.pool.fetch(
            "SELECT slug, content_hash FROM documents WHERE source = 'file'")}

        for path in files:
            text = path.read_text(encoding="utf-8")
            digest = hashlib.sha256(f"{CHUNKER_VERSION}\n{text}".encode()).hexdigest()
            slug = path.stem
            if existing.get(slug) == digest:
                summary["unchanged"].append(slug)
                continue
            await self._index_file(slug, text, digest)
            summary["indexed"].append(slug)

        gone = set(existing) - {p.stem for p in files}
        if gone:
            await self.pool.execute(
                "DELETE FROM documents WHERE source = 'file' AND slug = ANY($1::text[])", list(gone))
            summary["removed"] = sorted(gone)

        self.state, self.error = "ready", None
        log.info("knowledge base synced: %s", {k: len(v) for k, v in summary.items()})
        return summary

    async def index_agent_document(self, slug: str, title: str, doc_type: str, machine_type: str | None,
                                   markdown: str) -> None:
        """Index text written by an agent (e.g. an incident report) so future diagnoses can retrieve it."""
        front = f"---\ntitle: {title}\ndoc_type: {doc_type}\nmachine_type: {machine_type or ''}\n---\n"
        text = front + markdown
        await self._index_file(slug, text, hashlib.sha256(text.encode()).hexdigest(), source="agent")

    async def _index_file(self, slug: str, text: str, digest: str, source: str = "file") -> None:
        doc = parse_front_matter(text)
        title = doc.meta.get("title", slug)
        chunks = chunk_markdown(doc.body)
        if not chunks:
            return
        # Title + heading go into the embedded text so a chunk keeps its context.
        vectors = await embed_passages([f"{title}\n{c.heading}\n{c.content}" for c in chunks])
        async with self.pool.acquire() as conn, conn.transaction():
            doc_id = await conn.fetchval(
                """
                INSERT INTO documents (slug, title, doc_type, machine_type, content_hash, source)
                VALUES ($1, $2, $3, $4, $5, $6)
                ON CONFLICT (slug) DO UPDATE SET title = EXCLUDED.title, doc_type = EXCLUDED.doc_type,
                    machine_type = EXCLUDED.machine_type, content_hash = EXCLUDED.content_hash,
                    source = EXCLUDED.source, updated_at = now()
                RETURNING id
                """,
                slug, title, doc.meta.get("doc_type", "guide"), doc.meta.get("machine_type") or None, digest, source,
            )
            await conn.execute("DELETE FROM doc_chunks WHERE document_id = $1", doc_id)
            await conn.executemany(
                "INSERT INTO doc_chunks (document_id, chunk_index, heading, content, embedding) VALUES ($1, $2, $3, $4, $5)",
                [(doc_id, i, c.heading, c.content, vec) for i, (c, vec) in enumerate(zip(chunks, vectors))],
            )
        log.info("indexed %s (%d chunks)", slug, len(chunks))

    # ---------- reading ----------
    async def list_documents(self) -> dict:
        rows = await self.pool.fetch(
            """
            SELECT d.slug, d.title, d.doc_type, d.machine_type, d.source, d.updated_at, count(c.id) AS chunks
            FROM documents d LEFT JOIN doc_chunks c ON c.document_id = d.id
            GROUP BY d.id ORDER BY d.doc_type, d.title
            """
        )
        return {"state": self.state, "error": self.error,
                "documents": [{**dict(r), "updated_at": r["updated_at"].isoformat()} for r in rows]}

    async def search(self, query: str, machine_type: str | None = None, k: int = 5) -> dict:
        if self.state != "ready":
            return {"state": self.state, "error": self.error, "results": []}
        qvec = await embed_query(query)
        rows = await self.pool.fetch(
            """
            WITH scope AS (
                SELECT c.id, c.embedding, c.tsv
                FROM doc_chunks c JOIN documents d ON d.id = c.document_id
                WHERE $3::text IS NULL OR d.machine_type IS NULL OR d.machine_type = $3
            ),
            semantic AS (
                SELECT id, 1 - (embedding <=> $1) AS similarity,
                       row_number() OVER (ORDER BY embedding <=> $1) AS rank
                FROM scope ORDER BY embedding <=> $1 LIMIT $4
            ),
            keyword AS (
                SELECT id, row_number() OVER (ORDER BY ts_rank_cd(tsv, q) DESC) AS rank
                -- OR the terms (plainto_tsquery ANDs them), so natural questions still match; rank sorts it out.
                FROM scope, to_tsquery('english', replace(plainto_tsquery('english', $2)::text, '&', '|')) q
                WHERE tsv @@ q
                ORDER BY ts_rank_cd(tsv, q) DESC LIMIT $4
            ),
            fused AS (
                SELECT COALESCE(s.id, k.id) AS id,
                       COALESCE(1.0 / ($5 + s.rank), 0) + COALESCE(1.0 / ($5 + k.rank), 0) AS score,
                       s.rank AS semantic_rank, k.rank AS keyword_rank, s.similarity
                FROM semantic s FULL OUTER JOIN keyword k ON s.id = k.id
            )
            SELECT f.id AS chunk_id, f.score, f.semantic_rank, f.keyword_rank, f.similarity,
                   c.heading, c.content, d.slug, d.title, d.doc_type, d.machine_type
            FROM fused f JOIN doc_chunks c ON c.id = f.id JOIN documents d ON d.id = c.document_id
            ORDER BY f.score DESC LIMIT $6
            """,
            qvec, query, machine_type, CANDIDATES, RRF_K, k,
        )
        results = []
        for r in rows:
            item = dict(r)
            item["score"] = round(float(item["score"]), 5)
            item["similarity"] = None if item["similarity"] is None else round(float(item["similarity"]), 4)
            results.append(item)
        return {"state": self.state, "query": query, "machine_type": machine_type, "results": results}
