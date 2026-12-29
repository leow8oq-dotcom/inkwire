"""Deterministic mock LLM for dry runs and tests. Needs no API key.

It only rewrites the fetched source text: title, a short summary, numbers that
already appear in the source, and the original URL. That keeps the rest of the
pipeline (grounding, fact-check, guardrails) honest without calling a model.
"""

from __future__ import annotations

import json
import re

from inkwire.textutil import extract_numbers, strip_html, truncate_chars


class MockLLM:
    name = "mock"

    def complete_json(self, *, system: str, user: str) -> dict:
        payload = _extract_source_block(user)
        title = payload.get("title") or "Untitled"
        url = payload.get("url") or ""
        source_name = payload.get("source_name") or "source"
        source_text = payload.get("source_text") or title
        is_finance = bool(payload.get("is_finance"))
        summary = _best_summary(title, payload.get("summary") or source_text)
        numbers = _useful_numbers(source_text)[:2]
        number_bit = f" Figures: {', '.join(numbers)}." if numbers else ""

        # Leave room for the source URL; drafting.py appends it and enforces 280.
        post_en = truncate_chars(f"{title}. {summary}{number_bit}".strip(), 180)

        zh_numbers = f" 数字：{'、'.join(numbers)}。" if numbers else ""
        post_zh = f"【{source_name}】{title}。{summary}{zh_numbers}".strip()

        claims = [{"text": title, "source_url": url, "quote": ""}]
        for number in numbers:
            claims.append({"text": f"Source mentions {number}", "source_url": url, "quote": ""})
        return {
            "post_en": post_en,
            "post_zh": post_zh,
            "claims": claims,
            "is_finance": is_finance,
            "notes": "mock-llm",
        }


def _extract_source_block(user: str) -> dict:
    match = re.search(r"SOURCE_JSON_START\n(.*)\nSOURCE_JSON_END", user, flags=re.DOTALL)
    if match:
        return json.loads(match.group(1))
    return {"title": "Untitled", "url": "", "source_text": strip_html(user), "is_finance": False}


def _best_summary(title: str, text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if cleaned.lower().startswith(title.lower()):
        cleaned = cleaned[len(title) :].lstrip(" .:-")
    sentence = _first_sentence(cleaned) or title
    if sentence.lower() == title.lower():
        sentence = _first_sentence(cleaned[len(sentence) :]) or sentence
    return sentence[:180]


def _first_sentence(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return ""
    parts = re.split(r"(?<=[.!?。])\s+", text, maxsplit=1)
    return parts[0][:180]


def _useful_numbers(text: str) -> list[str]:
    useful: list[str] = []
    for token in extract_numbers(text):
        compact = token.replace(",", "").replace("$", "")
        if compact in {"0", "1"}:
            continue
        if compact.startswith("0") and not compact.startswith("0."):
            continue
        useful.append(token)
    return useful
