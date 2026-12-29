"""Shared dataclasses passed between fetch, rank, draft, and review."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class RawItem:
    """One news or filing item as fetched from a source, before storage."""

    source_id: str
    source_name: str
    source_type: str
    url: str
    title: str
    summary: str = ""
    content: str = ""
    published_at: datetime | None = None
    topics: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def text_for_grounding(self) -> str:
        parts = [self.title, self.summary, self.content]
        # Keep unique blocks so a short RSS summary is not dropped when the
        # article body is longer, and vice versa.
        seen: list[str] = []
        for part in parts:
            if part and part not in seen:
                seen.append(part)
        return "\n".join(seen).strip()


@dataclass
class StoredItem:
    id: int
    source_id: str
    source_name: str
    source_type: str
    url: str
    canonical_url: str
    title: str
    summary: str
    content: str
    published_at: datetime | None
    fetched_at: datetime
    content_hash: str
    topics: list[str]
    extra: dict[str, Any]
    source_weight: float = 1.0

    @property
    def text_for_grounding(self) -> str:
        parts = [self.title, self.summary, self.content]
        seen: list[str] = []
        for part in parts:
            if part and part not in seen:
                seen.append(part)
        return "\n".join(seen).strip()


@dataclass
class RankedItem:
    item: StoredItem
    score: float
    breakdown: dict[str, float]


@dataclass
class Claim:
    text: str
    source_url: str
    quote: str = ""


@dataclass
class DraftPayload:
    """Structured LLM output. Every claim must point at a fetched source URL."""

    post_en: str
    post_zh: str
    claims: list[Claim]
    is_finance: bool = False
    notes: str = ""


@dataclass
class FactCheckResult:
    ok: bool
    missing_numbers: list[str] = field(default_factory=list)
    long_quotes: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)


@dataclass
class GuardrailResult:
    ok: bool
    flagged_phrases: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)


@dataclass
class DraftRecord:
    id: int
    run_id: str
    item_id: int
    created_at: datetime
    status: str
    post_en: str
    post_zh: str
    claims: list[dict[str, Any]]
    factcheck: dict[str, Any]
    guardrail: dict[str, Any]
    ranking: dict[str, Any]
    source_url: str
    source_title: str
    source_name: str
    is_finance: bool
    edited: bool = False
