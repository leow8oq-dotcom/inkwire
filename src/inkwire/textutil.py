"""Small text helpers used by fetchers, dedup, fact-check, and drafting."""

from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "gclid",
    "fbclid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "ref",
    "ref_src",
}

# Numbers: 12, 12.5, 1,200, 10%, $3.2, 3.2bn. Years are included on purpose
# so a draft cannot invent a year that the source never mentioned.
NUMBER_RE = re.compile(
    r"""
    (?<![A-Za-z])
    (?:
        \$?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?
        |
        \$?\d+(?:\.\d+)?%?x?
        |
        \d+(?:\.\d+)?\s?(?:bn|billion|million|trillion|mn|m|k)
    )
    (?![A-Za-z])
    """,
    re.IGNORECASE | re.VERBOSE,
)

URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
WHITESPACE_RE = re.compile(r"\s+")
TAG_RE = re.compile(r"<[^>]+>")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    iso = value.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    if "<" in text and ">" in text:
        soup = BeautifulSoup(text, "html.parser")
        text = soup.get_text(" ", strip=True)
    return WHITESPACE_RE.sub(" ", text).strip()


def html_to_text(raw: str, max_chars: int = 8000) -> str:
    """Extract readable text from an article page. Scripts and chrome are dropped."""
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer", "form", "header", "aside"]):
        tag.decompose()
    article = soup.find("article") or soup.find("main") or soup.body or soup
    text = article.get_text(" ", strip=True)
    text = WHITESPACE_RE.sub(" ", text).strip()
    return text[:max_chars]


def normalize_url(url: str) -> str:
    """Canonical URL used as the first dedup key."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS
    ]
    query = urlencode(query_pairs, doseq=True)
    return urlunsplit((scheme, netloc, path, query, ""))


def content_hash(*parts: str) -> str:
    blob = "\n".join(p.strip().lower() for p in parts if p).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def jaccard(a: str, b: str) -> float:
    sa, sb = set(tokenize(a)), set(tokenize(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def sequence_ratio(a: str, b: str) -> float:
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def title_similarity(a: str, b: str) -> float:
    """Blend token overlap and character-level ratio. Explainable, no model required."""
    return 0.6 * jaccard(a, b) + 0.4 * sequence_ratio(a, b)


def strip_urls(text: str) -> str:
    return URL_RE.sub(" ", text or "")


def extract_numbers(text: str) -> list[str]:
    """Return unique number tokens, ignoring digits that only appear inside URLs."""
    cleaned = strip_urls(text or "")
    found: list[str] = []
    seen: set[str] = set()
    for match in NUMBER_RE.finditer(cleaned):
        token = match.group(0)
        key = normalize_number(token)
        if key and key not in seen:
            seen.add(key)
            found.append(token)
    return found


def normalize_number(token: str) -> str:
    t = token.lower().strip()
    t = t.replace(",", "").replace("$", "").replace("%", "").replace("x", "")
    t = t.replace("billion", "bn").replace("million", "mn").replace("trillion", "tn")
    t = WHITESPACE_RE.sub("", t)
    if t.endswith("m") and t[:-1].replace(".", "", 1).isdigit():
        t = t[:-1] + "mn"
    return t


def number_appears_in(token: str, source_text: str) -> bool:
    """True if the draft number can be found in the source after light normalisation."""
    needle = normalize_number(token)
    if not needle:
        return True
    haystack = source_text or ""
    if token in haystack or needle in haystack.replace(",", ""):
        return True
    source_numbers = {normalize_number(n) for n in extract_numbers(haystack)}
    if needle in source_numbers:
        return True
    # 10% should match a source that wrote "10 percent" or just "10".
    bare = needle.rstrip("%")
    if bare in source_numbers:
        return True
    compact_source = haystack.replace(",", "").lower()
    return bare in compact_source


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def clip_words(text: str, max_words: int) -> str:
    words = re.findall(r"\S+", text or "")
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words])


def truncate_chars(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    cut = text[: limit - 1].rstrip()
    return cut + "…"
