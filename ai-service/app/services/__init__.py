"""Service layer modules for /api/v2 (including SQLite FTS5/BM25 RAG)."""

from app.services.rag_fts5_v2 import (
    DEFAULT_DEV_CORPUS_PATH,
    MAX_EXCERPT_CHARS,
    IndexedRagChunk,
    SqliteFts5RagIndex,
    SqliteFts5RagRetriever,
    normalize_vi_search,
)

__all__ = [
    "DEFAULT_DEV_CORPUS_PATH",
    "MAX_EXCERPT_CHARS",
    "IndexedRagChunk",
    "SqliteFts5RagIndex",
    "SqliteFts5RagRetriever",
    "normalize_vi_search",
]
