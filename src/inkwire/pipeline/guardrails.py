"""Advice guardrail. Finance drafts may summarise facts; they must not recommend trades."""

from __future__ import annotations

import re

from inkwire.models import GuardrailResult

# Word-boundary checks for English so "buyer" / "seller" / "buyback" do not trip.
EN_WORD_PHRASES = {
    "buy",
    "sell",
    "buying",
    "selling",
    "overweight",
    "underweight",
}


def check_advice(post_en: str, post_zh: str, phrases: list[str]) -> GuardrailResult:
    text_en = post_en or ""
    text_zh = post_zh or ""
    combined = f"{text_en}\n{text_zh}"
    flagged: list[str] = []
    for phrase in phrases:
        if not phrase:
            continue
        if _contains(combined, phrase):
            flagged.append(phrase)
    details = [f"advice-like phrase: {p}" for p in flagged]
    return GuardrailResult(ok=not flagged, flagged_phrases=flagged, details=details)


def _contains(text: str, phrase: str) -> bool:
    if re.search(r"[\u4e00-\u9fff]", phrase):
        return phrase in text
    if phrase.lower() in EN_WORD_PHRASES or " " not in phrase:
        pattern = r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])"
        return re.search(pattern, text, flags=re.IGNORECASE) is not None
    return phrase.lower() in text.lower()


def looks_like_finance(
    topics: list[str],
    title: str,
    source_type: str,
    text: str = "",
) -> bool:
    if source_type == "edgar":
        return True
    # A mixed source such as Hacker News may carry both ai and finance tags.
    # Only treat the item as finance when the title or source text actually
    # discusses markets, filings, or crypto.
    if topics == ["finance"]:
        return True
    blob = f"{title} {text}"
    needles = [
        "stock",
        "stocks",
        "shares",
        "earnings",
        "crypto",
        "cryptocurrency",
        "bitcoin",
        "ethereum",
        "ipo",
        "8-k",
        "nasdaq",
        "valuation",
        "sec filing",
        "price target",
    ]
    # Word boundaries so "crypto" does not match "cryptanalysis".
    import re

    for needle in needles:
        pattern = r"(?<![A-Za-z0-9])" + re.escape(needle) + r"(?![A-Za-z0-9])"
        if re.search(pattern, blob, flags=re.IGNORECASE):
            return True
    return False


def ensure_disclaimer(post_en: str, post_zh: str, disclaimer_en: str, disclaimer_zh: str, max_en: int) -> tuple[str, str]:
    en = post_en.strip()
    zh = post_zh.strip()
    if disclaimer_en.lower() not in en.lower():
        extra = " " + disclaimer_en
        if len(en) + len(extra) <= max_en:
            en = en + extra
        else:
            # Keep the English post inside 280 characters, including the disclaimer.
            budget = max_en - len(extra)
            en = (en[: max(0, budget - 1)].rstrip() + "…") + extra if budget > 1 else disclaimer_en[:max_en]
    if disclaimer_zh not in zh:
        zh = zh + " " + disclaimer_zh
    return en, zh
