"""Deduplicate items by canonical URL, content hash, then title similarity.

Embeddings are optional. The default path is fully local and explainable:
normalise the URL, hash title+URL, then compare titles with a Jaccard/ratio blend.
"""

from __future__ import annotations

from typing import Callable

from inkwire.models import StoredItem
from inkwire.textutil import title_similarity


def dedup_items(
    items: list[StoredItem],
    *,
    title_threshold: float = 0.88,
    embed_fn: Callable[[str], list[float]] | None = None,
    embed_threshold: float = 0.92,
) -> list[StoredItem]:
    kept: list[StoredItem] = []
    seen_urls: set[str] = set()
    seen_hashes: set[str] = set()
    embeddings: list[list[float] | None] = []

    for item in items:
        if item.canonical_url in seen_urls:
            continue
        if item.content_hash in seen_hashes:
            continue
        duplicate = False
        item_vec = embed_fn(item.title) if embed_fn else None
        for idx, prev in enumerate(kept):
            if title_similarity(item.title, prev.title) >= title_threshold:
                duplicate = True
                break
            if item_vec is not None and embeddings[idx] is not None:
                if cosine(item_vec, embeddings[idx] or []) >= embed_threshold:
                    duplicate = True
                    break
        if duplicate:
            continue
        kept.append(item)
        seen_urls.add(item.canonical_url)
        seen_hashes.add(item.content_hash)
        embeddings.append(item_vec)
    return kept


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
