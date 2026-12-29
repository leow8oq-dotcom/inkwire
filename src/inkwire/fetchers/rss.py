"""RSS / Atom fetcher for official AI company blogs."""

from __future__ import annotations

import feedparser

from inkwire.config import AppConfig, SourceConfig
from inkwire.http import HttpClient, HttpError
from inkwire.models import RawItem
from inkwire.textutil import parse_datetime, strip_html


class RssFetcher:
    def __init__(self, source: SourceConfig, config: AppConfig):
        self.source = source
        self.config = config

    def fetch(self, client: HttpClient) -> list[RawItem]:
        if not self.source.url:
            raise HttpError(f"RSS source {self.source.id} is missing url")
        response = client.get(self.source.url, accept="application/rss+xml, application/atom+xml, application/xml, text/xml")
        if response.status_code >= 400:
            raise HttpError(f"{self.source.id} RSS HTTP {response.status_code}")
        return parse_rss_feed(
            response.text,
            source=self.source,
            max_items=int(self.config.section("fetch").get("max_items_per_source", 20)),
        )


def parse_rss_feed(xml_text: str, *, source: SourceConfig, max_items: int = 20) -> list[RawItem]:
    parsed = feedparser.parse(xml_text)
    items: list[RawItem] = []
    for entry in parsed.entries[:max_items]:
        url = (entry.get("link") or "").strip()
        title = strip_html(entry.get("title") or "")
        if not url or not title:
            continue
        summary = strip_html(entry.get("summary") or entry.get("description") or "")
        content = ""
        if entry.get("content"):
            content = strip_html(entry["content"][0].get("value") or "")
        published = parse_datetime(entry.get("published") or entry.get("updated") or "")
        items.append(
            RawItem(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                url=url,
                title=title,
                summary=summary,
                content=content or summary,
                published_at=published,
                topics=list(source.topics),
                extra={"feed_id": entry.get("id") or url},
            )
        )
    return items
