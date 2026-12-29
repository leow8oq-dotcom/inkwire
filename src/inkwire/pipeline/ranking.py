"""Explainable ranking: source weight, recency, keyword match, HN points."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from inkwire.fetchers.hackernews import keyword_matches
from inkwire.models import RankedItem, StoredItem
from inkwire.textutil import utcnow


def rank_items(
    items: list[StoredItem],
    *,
    weights: dict[str, float],
    keywords: list[str],
    half_life_hours: float = 36,
    now: datetime | None = None,
) -> list[RankedItem]:
    now = now or utcnow()
    ranked = [
        RankedItem(item=item, score=0.0, breakdown={})
        for item in items
    ]
    for row in ranked:
        row.breakdown = score_breakdown(
            row.item,
            weights=weights,
            keywords=keywords,
            half_life_hours=half_life_hours,
            now=now,
        )
        row.score = row.breakdown["total"]
    ranked.sort(key=lambda r: r.score, reverse=True)
    return ranked


def score_breakdown(
    item: StoredItem,
    *,
    weights: dict[str, float],
    keywords: list[str],
    half_life_hours: float,
    now: datetime,
) -> dict[str, float]:
    source = min(max(item.source_weight, 0.0), 2.0) / 2.0
    recency = recency_score(item.published_at, now, half_life_hours)
    text = f"{item.title} {item.summary}"
    matched = keyword_matches(text, keywords)
    keyword = min(1.0, len(matched) / 3.0) if keywords else 0.0
    hn_points = hn_score(item.extra.get("hn_score"))
    total = (
        weights.get("source", 0.35) * source
        + weights.get("recency", 0.30) * recency
        + weights.get("keyword", 0.20) * keyword
        + weights.get("hn_points", 0.15) * hn_points
    )
    return {
        "source": round(source, 4),
        "recency": round(recency, 4),
        "keyword": round(keyword, 4),
        "hn_points": round(hn_points, 4),
        "total": round(total, 4),
        "matched_keywords": matched,  # type: ignore[dict-item]
    }


def recency_score(published_at: datetime | None, now: datetime, half_life_hours: float) -> float:
    if published_at is None:
        return 0.3
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    age_hours = max(0.0, (now - published_at).total_seconds() / 3600.0)
    if half_life_hours <= 0:
        return 1.0
    return math.pow(0.5, age_hours / half_life_hours)


def hn_score(score: object) -> float:
    try:
        points = float(score)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    if points <= 0:
        return 0.0
    return min(1.0, math.log1p(points) / math.log1p(500))


def select_top(ranked: list[RankedItem], pick_min: int, pick_max: int) -> list[RankedItem]:
    if not ranked:
        return []
    n = min(pick_max, len(ranked))
    if n < pick_min:
        return ranked[:n]
    return ranked[:n]
