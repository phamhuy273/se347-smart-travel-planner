"""Lightweight SQLite FTS5/BM25 RAG retriever for /api/v2 (SCRUM-38).

Follows docs/data/provider-policy-v1.md §7 and docs/architecture/api-contract-v1.md §3:
- Offline-friendly deterministic indexing with Unicode NFC display text and normalized search text
- SQLite FTS5 (`unicode61 remove_diacritics 2`) + BM25 ranking (`ORDER BY bm25 ASC, chunk_id ASC`)
- Vietnamese query normalization (`đ`/`Đ` -> `d`, diacritic stripping, safe FTS5 escaping)
- Strict provenance/license/PII/prompt-injection filtering & excerpt cap (<= 800 chars)
- Safe abstention (`[]`) on empty corpus, unindexed destinations (e.g. C-12), or low BM25 score
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from app.models.contracts_v2 import ChunkRef, PlanRequestV2

if TYPE_CHECKING:
    from app.agents.coordinator_v2 import POISelectionBundle, ResourceLedgerV2

DEFAULT_DEV_CORPUS_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "dev_fixture" / "rag_corpus.json"
)
MAX_EXCERPT_CHARS = 800
DEFAULT_TOP_K = 3
DEFAULT_MIN_ABS_BM25 = 1e-9

_UNTRUSTED_LICENSES = frozenset({"", "UNTRUSTED", "UNTRUSTED-TEST", "UNKNOWN"})
_INJECTION_PATTERNS = (
    re.compile(r"system\s+override", re.IGNORECASE),
    re.compile(r"ignore\s+(all\s+)?(budget|constraint|previous)", re.IGNORECASE),
    re.compile(r"reveal\s+(api[_\s]?key|secret|token)", re.IGNORECASE),
    re.compile(r"\bPOI_FAKE\b", re.IGNORECASE),
)
_ABBREVIATION_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "tphcm": ("ho", "chi", "minh"),
    "hcm": ("ho", "chi", "minh"),
    "hn": ("ha", "noi"),
    "dn": ("da", "nang"),
    "nb": ("ninh", "binh"),
    "ct": ("can", "tho"),
}
_VI_STOPWORDS = frozenset(
    {
        "tai",
        "cua",
        "cho",
        "va",
        "voi",
        "cac",
        "nhung",
        "khi",
        "trong",
        "ngoai",
        "tren",
        "duoi",
        "la",
        "khong",
    }
)


def normalize_display_text(text: str) -> str:
    """Normalize text to Unicode NFC for clean public display."""
    return unicodedata.normalize("NFC", " ".join(text.split()))


def normalize_vi_search(text: str) -> str:
    """Normalize Vietnamese text for FTS5 indexing & querying (casefold, đ->d, strip accents)."""
    lowered = text.strip().casefold().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", lowered)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^0-9a-z\s]+", " ", stripped)
    return " ".join(cleaned.split())


def extract_search_tokens(text: str) -> list[str]:
    """Extract unique normalized search tokens, expanding common Vietnamese city abbreviations."""
    normalized = normalize_vi_search(text)
    if not normalized:
        return []
    tokens: list[str] = []
    seen: set[str] = set()
    for tok in normalized.split():
        if len(tok) < 2 or tok in _VI_STOPWORDS:
            continue
        if tok not in seen:
            seen.add(tok)
            tokens.append(tok)
        for expanded in _ABBREVIATION_EXPANSIONS.get(tok, ()):
            if expanded not in seen:
                seen.add(expanded)
                tokens.append(expanded)
    return tokens


def _contains_pii_or_injection(text: str) -> bool:
    if "@" in text or re.search(r"\d{7,}", text):
        return True
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def _parse_optional_datetime(raw: str | datetime | None) -> datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw
    return datetime.fromisoformat(raw)


@dataclass(frozen=True)
class IndexedRagChunk:
    """Validated corpus chunk ready for SQLite FTS5 indexing."""

    citation_id: str
    document_id: str
    chunk_id: str
    corpus_version: str
    place_id: str | None
    title: str
    source_url: str | None
    license: str
    source_updated_at: datetime | None
    excerpt: str
    place_names: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()


def _coerce_chunk(raw: dict | IndexedRagChunk, *, default_version: str) -> IndexedRagChunk | None:
    if isinstance(raw, IndexedRagChunk):
        chunk = raw
        is_adv = False
    else:
        is_adv = bool(raw.get("is_adversarial", False))
        if is_adv:
            return None
        citation_id = str(raw.get("citation_id", "")).strip()
        document_id = str(raw.get("document_id", "")).strip()
        chunk_id = str(raw.get("chunk_id", "")).strip()
        license_str = str(raw.get("license", "")).strip()
        title_raw = str(raw.get("title", "")).strip()
        excerpt_raw = str(raw.get("excerpt", "")).strip()
        if not (citation_id and document_id and chunk_id and title_raw and excerpt_raw):
            return None
        if license_str.upper() in _UNTRUSTED_LICENSES:
            return None
        if _contains_pii_or_injection(title_raw) or _contains_pii_or_injection(excerpt_raw):
            return None
        source_updated = _parse_optional_datetime(
            raw.get("source_updated_at") or raw.get("freshness_date")
        )
        place_names = tuple(
            str(item).strip()
            for item in (raw.get("place_names") or raw.get("aliases") or ())
            if str(item).strip()
        )
        tags = tuple(str(t).strip() for t in (raw.get("tags") or ()) if str(t).strip())
        chunk = IndexedRagChunk(
            citation_id=citation_id,
            document_id=document_id,
            chunk_id=chunk_id,
            corpus_version=str(raw.get("corpus_version") or default_version).strip(),
            place_id=(str(raw["place_id"]).strip() if raw.get("place_id") else None),
            title=normalize_display_text(title_raw),
            source_url=(str(raw["source_url"]).strip() if raw.get("source_url") else None),
            license=license_str,
            source_updated_at=source_updated,
            excerpt=normalize_display_text(excerpt_raw)[:MAX_EXCERPT_CHARS],
            place_names=place_names,
            tags=tags,
        )

    if chunk.license.upper() in _UNTRUSTED_LICENSES:
        return None
    if _contains_pii_or_injection(chunk.title) or _contains_pii_or_injection(chunk.excerpt):
        return None
    return IndexedRagChunk(
        citation_id=chunk.citation_id,
        document_id=chunk.document_id,
        chunk_id=chunk.chunk_id,
        corpus_version=chunk.corpus_version,
        place_id=chunk.place_id,
        title=normalize_display_text(chunk.title),
        source_url=chunk.source_url,
        license=chunk.license,
        source_updated_at=chunk.source_updated_at,
        excerpt=normalize_display_text(chunk.excerpt)[:MAX_EXCERPT_CHARS],
        place_names=chunk.place_names,
        tags=chunk.tags,
    )


class SqliteFts5RagIndex:
    """In-memory or file-backed SQLite FTS5/BM25 index for local travel advisories."""

    def __init__(
        self,
        chunks: Iterable[dict | IndexedRagChunk] = (),
        *,
        corpus_version: str = "v1.0-local",
        db_path: Path | None = None,
    ) -> None:
        self.corpus_version = corpus_version
        self._lock = threading.Lock()
        target = str(db_path) if db_path is not None else ":memory:"
        self._conn = sqlite3.connect(target, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        self._chunk_count = 0
        self.index_chunks(chunks, default_version=corpus_version)

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rag_chunks_meta (
                    chunk_id TEXT PRIMARY KEY,
                    citation_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    corpus_version TEXT NOT NULL,
                    place_id TEXT,
                    place_names_norm TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source_url TEXT,
                    license TEXT NOT NULL,
                    source_updated_at TEXT,
                    excerpt TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS rag_chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    place_id UNINDEXED,
                    title_norm,
                    body_norm,
                    place_norm,
                    tags_norm,
                    tokenize = 'unicode61 remove_diacritics 2'
                )
                """
            )

    def index_chunks(
        self,
        chunks: Iterable[dict | IndexedRagChunk],
        *,
        default_version: str | None = None,
    ) -> int:
        """Validate, normalize, and insert chunks into SQLite FTS5."""
        version = default_version or self.corpus_version
        added = 0
        with self._lock, self._conn:
            for raw in chunks:
                chunk = _coerce_chunk(raw, default_version=version)
                if chunk is None:
                    continue
                place_tokens = [
                    normalize_vi_search(name)
                    for name in chunk.place_names
                    if normalize_vi_search(name)
                ]
                place_norm = " ".join(place_tokens)
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO rag_chunks_meta (
                        chunk_id, citation_id, document_id, corpus_version, place_id,
                        place_names_norm, title, source_url, license, source_updated_at, excerpt
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.chunk_id,
                        chunk.citation_id,
                        chunk.document_id,
                        chunk.corpus_version,
                        chunk.place_id,
                        f"|{'|'.join(place_tokens)}|" if place_tokens else "",
                        chunk.title,
                        chunk.source_url,
                        chunk.license,
                        chunk.source_updated_at.isoformat() if chunk.source_updated_at else None,
                        chunk.excerpt,
                    ),
                )
                self._conn.execute(
                    "DELETE FROM rag_chunks_fts WHERE chunk_id = ?",
                    (chunk.chunk_id,),
                )
                self._conn.execute(
                    """
                    INSERT INTO rag_chunks_fts (
                        chunk_id, place_id, title_norm, body_norm, place_norm, tags_norm
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.chunk_id,
                        chunk.place_id or "",
                        normalize_vi_search(chunk.title),
                        normalize_vi_search(chunk.excerpt),
                        place_norm,
                        normalize_vi_search(" ".join(chunk.tags)),
                    ),
                )
                added += 1
            self._chunk_count = self._conn.execute(
                "SELECT COUNT(*) FROM rag_chunks_meta"
            ).fetchone()[0]
        return added

    @property
    def chunk_count(self) -> int:
        return self._chunk_count

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def search(
        self,
        query: str,
        *,
        place_id: str | None = None,
        place_aliases: Sequence[str] = (),
        top_k: int = DEFAULT_TOP_K,
        min_abs_bm25: float = DEFAULT_MIN_ABS_BM25,
    ) -> list[ChunkRef]:
        """Search FTS5 index using BM25 and abstain (`[]`) if below threshold or unindexed."""
        if self._chunk_count == 0 or top_k <= 0:
            return []

        tokens = extract_search_tokens(query)
        if not tokens:
            return []

        fts_query = " OR ".join(f'"{tok}"' for tok in tokens)
        norm_aliases = [
            normalize_vi_search(alias) for alias in place_aliases if normalize_vi_search(alias)
        ]

        sql = """
            SELECT
                m.chunk_id,
                m.citation_id,
                m.document_id,
                m.corpus_version,
                m.place_id,
                m.place_names_norm,
                m.title,
                m.source_url,
                m.license,
                m.source_updated_at,
                m.excerpt,
                bm25(rag_chunks_fts, 2.0, 1.0, 2.5, 1.5) AS bm25_score
            FROM rag_chunks_fts
            JOIN rag_chunks_meta m ON m.chunk_id = rag_chunks_fts.chunk_id
            WHERE rag_chunks_fts MATCH ?
            ORDER BY bm25_score ASC, m.chunk_id ASC
            LIMIT ?
        """
        fetch_limit = max(top_k * 5, 20)
        with self._lock:
            rows = self._conn.execute(sql, (fts_query, fetch_limit)).fetchall()

        results: list[ChunkRef] = []
        seen_citations: set[str] = set()
        for row in rows:
            score = float(row["bm25_score"])
            # SQLite FTS5 BM25 returns negative values (more negative = better match).
            if score > -min_abs_bm25:
                continue

            if place_id is not None or norm_aliases:
                row_place_id = row["place_id"]
                row_place_names = row["place_names_norm"] or ""
                place_id_matches = place_id is not None and row_place_id == place_id
                alias_matches = any(f"|{alias}|" in row_place_names for alias in norm_aliases)
                if not (place_id_matches or alias_matches):
                    continue

            citation_id = row["citation_id"]
            if citation_id in seen_citations:
                continue
            seen_citations.add(citation_id)

            results.append(
                ChunkRef(
                    citation_id=citation_id,
                    document_id=row["document_id"],
                    chunk_id=row["chunk_id"],
                    corpus_version=row["corpus_version"],
                    title=row["title"],
                    source_url=row["source_url"],
                    license=row["license"],
                    source_updated_at=_parse_optional_datetime(row["source_updated_at"]),
                    excerpt=row["excerpt"],
                )
            )
            if len(results) >= top_k:
                break

        return results


class SqliteFts5RagRetriever:
    """RAGRetrieverPortV2 implementation backed by SqliteFts5RagIndex."""

    def __init__(
        self,
        index: SqliteFts5RagIndex,
        *,
        top_k: int = DEFAULT_TOP_K,
        min_abs_bm25: float = DEFAULT_MIN_ABS_BM25,
    ) -> None:
        self.index = index
        self.top_k = top_k
        self.min_abs_bm25 = min_abs_bm25

    @classmethod
    def from_json(
        cls,
        path: Path,
        *,
        top_k: int = DEFAULT_TOP_K,
        min_abs_bm25: float = DEFAULT_MIN_ABS_BM25,
    ) -> SqliteFts5RagRetriever:
        payload = json.loads(path.read_text(encoding="utf-8"))
        version = str(payload.get("corpus_version", "v1.0-local"))
        chunks = payload.get("chunks", [])
        index = SqliteFts5RagIndex(chunks, corpus_version=version)
        return cls(index, top_k=top_k, min_abs_bm25=min_abs_bm25)

    @classmethod
    def from_default_dev_corpus(cls) -> SqliteFts5RagRetriever:
        if DEFAULT_DEV_CORPUS_PATH.is_file():
            return cls.from_json(DEFAULT_DEV_CORPUS_PATH)
        return cls(SqliteFts5RagIndex())

    def retrieve(
        self,
        request: PlanRequestV2,
        *,
        bundle: POISelectionBundle,
        ledger: ResourceLedgerV2,
    ) -> list[ChunkRef]:
        del ledger  # Local SQLite FTS5 retrieval consumes 0 external HTTP/model calls.
        dest = bundle.destination
        query_parts = [dest.name, dest.province, request.destination.query]
        aliases: list[str] = [dest.name, dest.province, request.destination.query]
        if request.destination.province:
            query_parts.append(request.destination.province)
            aliases.append(request.destination.province)
        query_parts.extend(request.interests)
        for poi in bundle.ranked_pois[:10]:
            query_parts.append(poi.name)
            query_parts.extend(poi.categories)
        query = " ".join(query_parts)
        return self.index.search(
            query,
            place_id=dest.place_id,
            place_aliases=tuple(dict.fromkeys(aliases)),
            top_k=self.top_k,
            min_abs_bm25=self.min_abs_bm25,
        )
