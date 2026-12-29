"""Programmatic fact-check: every number in a draft must appear in the source text.

This is deliberately simple. It will not catch a swapped adjective, but it does
catch the most common LLM failure mode: inventing a figure that was never fetched.
"""

from __future__ import annotations

from inkwire.models import FactCheckResult
from inkwire.textutil import extract_numbers, number_appears_in, word_count


def fact_check_draft(
    *,
    post_en: str,
    post_zh: str,
    source_text: str,
    claims: list[dict] | None = None,
    max_quote_words: int = 25,
) -> FactCheckResult:
    draft_text = f"{post_en}\n{post_zh}"
    missing: list[str] = []
    details: list[str] = []
    for number in extract_numbers(draft_text):
        if not number_appears_in(number, source_text):
            missing.append(number)
            details.append(f"number {number!r} not found in source text")

    long_quotes: list[str] = []
    for claim in claims or []:
        quote = (claim.get("quote") or "").strip()
        if quote and word_count(quote) > max_quote_words:
            long_quotes.append(quote)
            details.append(f"quote exceeds {max_quote_words} words")
        url = claim.get("source_url") or ""
        if not url:
            details.append("claim is missing source_url")

    ok = not missing and not long_quotes and all(
        (c.get("source_url") for c in (claims or []))
    )
    if not claims:
        details.append("draft has no claims mapped to source URLs")
        ok = False
    return FactCheckResult(ok=ok, missing_numbers=missing, long_quotes=long_quotes, details=details)
