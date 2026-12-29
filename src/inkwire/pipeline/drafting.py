"""Grounded draft generation.

RAG here is intentionally small: retrieve one fetched item, feed the model only
that item's source text, and require JSON claims that point back to the URL.
The model is not allowed to browse, recall prices, or give investment advice.
"""

from __future__ import annotations

import json

from inkwire.llm.base import LLMProvider
from inkwire.models import Claim, DraftPayload, StoredItem
from inkwire.pipeline.guardrails import ensure_disclaimer, looks_like_finance
from inkwire.textutil import truncate_chars, word_count

SYSTEM_PROMPT = """You write short bilingual X post drafts for a personal news digest.

Hard rules:
- Use ONLY the SOURCE_TEXT provided in the user message. If a fact is not in SOURCE_TEXT, omit it.
- Do not browse, do not use outside knowledge, do not invent numbers, dates, or quotes.
- Write original short summaries. Do not copy long passages. Any direct quote must be at most 25 words and must appear in SOURCE_TEXT.
- Every number and every factual claim must map to the given source URL in the claims array.
- Finance content is a factual summary only. Never recommend buying, selling, holding, or shorting. Never give a price target. Never give personalised advice.
- English post (post_en) must be at most 280 characters, including the source URL.
- Chinese post (post_zh) must be Simplified Chinese.
- If the item is about stocks, filings, crypto, or markets, set is_finance to true.
- Return a single JSON object with keys: post_en, post_zh, claims, is_finance, notes.
- claims is a list of objects: {text, source_url, quote}. quote may be empty.

This tool only produces drafts. It never posts to X.
"""


def build_user_prompt(item: StoredItem, *, is_finance: bool) -> str:
    source = {
        "title": item.title,
        "url": item.url,
        "source_name": item.source_name,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "is_finance": is_finance,
        "summary": item.summary,
        "source_text": item.text_for_grounding[:8000],
    }
    return (
        "Draft one X post from this fetched item.\n"
        "SOURCE_JSON_START\n"
        f"{json.dumps(source, ensure_ascii=False, indent=2)}\n"
        "SOURCE_JSON_END\n"
        "SOURCE_TEXT begins below. Treat it as the only evidence.\n"
        f"{item.text_for_grounding[:8000]}\n"
        "SOURCE_TEXT ends.\n"
    )


def generate_draft(
    item: StoredItem,
    provider: LLMProvider,
    *,
    max_english_chars: int = 280,
    max_quote_words: int = 25,
    disclaimer_en: str = "Not investment advice.",
    disclaimer_zh: str = "本文不构成投资建议。",
) -> DraftPayload:
    is_finance = looks_like_finance(
        item.topics, item.title, item.source_type, f"{item.title} {item.summary}"
    )
    raw = provider.complete_json(
        system=SYSTEM_PROMPT,
        user=build_user_prompt(item, is_finance=is_finance),
    )
    payload = parse_draft_payload(raw, default_url=item.url)
    payload.is_finance = payload.is_finance or is_finance

    # Enforce quote cap even if the model ignored the prompt.
    for claim in payload.claims:
        if claim.quote and word_count(claim.quote) > max_quote_words:
            claim.quote = " ".join(claim.quote.split()[:max_quote_words])
        if not claim.source_url:
            claim.source_url = item.url

    post_en = payload.post_en.strip()
    post_zh = payload.post_zh.strip()
    if item.url not in post_en:
        post_en = f"{post_en} {item.url}".strip()
    if item.url not in post_zh:
        post_zh = f"{post_zh} {item.url}".strip()

    if payload.is_finance:
        post_en, post_zh = ensure_disclaimer(
            post_en, post_zh, disclaimer_en, disclaimer_zh, max_english_chars
        )
    if len(post_en) > max_english_chars:
        # Keep the URL and disclaimer if present; clip the lead.
        post_en = _fit_english(post_en, item.url, max_english_chars, payload.is_finance, disclaimer_en)

    payload.post_en = post_en
    payload.post_zh = post_zh
    if not payload.claims:
        payload.claims = [Claim(text=item.title, source_url=item.url)]
    return payload


def parse_draft_payload(raw: dict, *, default_url: str) -> DraftPayload:
    claims = []
    for row in raw.get("claims") or []:
        if not isinstance(row, dict):
            continue
        claims.append(
            Claim(
                text=str(row.get("text") or "").strip(),
                source_url=str(row.get("source_url") or default_url).strip(),
                quote=str(row.get("quote") or "").strip(),
            )
        )
    return DraftPayload(
        post_en=str(raw.get("post_en") or "").strip(),
        post_zh=str(raw.get("post_zh") or "").strip(),
        claims=claims,
        is_finance=bool(raw.get("is_finance")),
        notes=str(raw.get("notes") or ""),
    )


def _fit_english(post: str, url: str, limit: int, is_finance: bool, disclaimer: str) -> str:
    suffix_parts = []
    if url and url not in " ".join(suffix_parts):
        suffix_parts.append(url)
    if is_finance and disclaimer.lower() not in post.lower():
        suffix_parts.append(disclaimer)
    elif is_finance:
        suffix_parts.append(disclaimer)
    suffix = " ".join(suffix_parts)
    body = post.replace(url, "").replace(disclaimer, "").strip()
    budget = limit - len(suffix) - 1
    if budget < 8:
        return truncate_chars(f"{url} {disclaimer if is_finance else ''}".strip(), limit)
    return f"{truncate_chars(body, budget)} {suffix}".strip()
