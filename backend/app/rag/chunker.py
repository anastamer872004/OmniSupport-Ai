"""Multilingual recursive text chunking with Arabic normalization."""

import re
from dataclasses import dataclass

from app.ai.text_normalizer import ArabicTextNormalizer

DEFAULT_CHUNK_SIZE = 550
DEFAULT_CHUNK_OVERLAP = 80
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?\u061F\n])\s+")


@dataclass(frozen=True)
class TextChunk:
    """Normalized document segment ready for embedding and indexing."""

    chunk_index: int
    content: str
    normalized_content: str
    token_count: int


class RecursiveTextChunker:
    """Splits documents along paragraph and sentence boundaries with overlap."""

    def __init__(
        self,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    ) -> None:
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    def chunk(self, text: str) -> list[TextChunk]:
        """Split raw document text into overlapping normalized TextChunk objects."""
        cleaned = text.strip()
        if not cleaned:
            return []

        paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
        units = self._expand_long_paragraphs(paragraphs)
        raw_chunks = self._pack_units(units)

        result: list[TextChunk] = []
        for idx, content in enumerate(raw_chunks):
            normalized = ArabicTextNormalizer.normalize(content)
            result.append(
                TextChunk(
                    chunk_index=idx,
                    content=content,
                    normalized_content=normalized,
                    token_count=len(normalized.split()),
                )
            )
        return result

    def _expand_long_paragraphs(self, paragraphs: list[str]) -> list[str]:
        """Split paragraphs exceeding chunk_size into sentence units."""
        units: list[str] = []
        for para in paragraphs:
            if len(para) <= self._chunk_size:
                units.append(para)
            else:
                units.extend(s.strip() for s in SENTENCE_SPLIT_RE.split(para) if s.strip())
        return units

    def _pack_units(self, units: list[str]) -> list[str]:
        """Pack text units into size-bounded chunks preserving trailing overlap."""
        chunks: list[str] = []
        current = ""
        for unit in units:
            candidate = f"{current}\n{unit}".strip() if current else unit
            if len(candidate) <= self._chunk_size:
                current = candidate
                continue

            if current:
                chunks.append(current)
                overlap = current[-self._chunk_overlap :].strip()
                current = f"{overlap} {unit}".strip() if overlap else unit
            else:
                chunks.append(unit[: self._chunk_size].strip())
                current = unit[self._chunk_size - self._chunk_overlap :].strip()

        if current:
            chunks.append(current)
        return chunks
