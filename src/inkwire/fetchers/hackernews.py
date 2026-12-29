"""Hacker News top stories via the official Firebase API, filtered by keywords."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import re

from inkwire.config import AppConfig, SourceConfig
from inkwire.http import HttpClient, HttpError
from inkwire.models import RawItem


def keyword_matches(haystack: str, keywords: list[str]) -> list[str]:
    """Match keywords with word boundaries so 'AI' does not hit 'said'."""
    matched: list[str] = []
    text = haystack or ""
    for kw in keywords:
        pattern = r"(?<![A-Za-z0-9])" + re.escape(kw) + r"(?![A-Za-z0-9])"
        if re.search(pattern, text, flags=re.IGNORECASE):
            matched.append(kw)
    return matched


class HackerNewsFetcher:
    def __init__(self, source: SourceConfig, config: AppConfig):
        self.source = source
        self.config = config
        self.hn = config.section("hackernews")

    def fetch(self, client: HttpClient) -> list[RawItem]:
        top_url = self.hn.get("topstories_url", "https://hacker-news.firebaseio.com/v0/topstories.json")
        response = client.get(top_url, accept="application/json")
        if response.status_code >= 400:
            raise HttpError(f"HN topstories HTTP {response.status_code}")
        ids = json.loads(response.text)
        max_stories = int(self.hn.get("max_stories", 60))
        min_score = int(self.hn.get("min_score", 0))
        keywords = [k.lower() for k in self.hn.get("keywords") or []]
        item_tmpl = self.hn.get("item_url", "https://hacker-news.firebaseio.com/v0/item/{id}.json")

        items: list[RawItem] = []
        for story_id in ids[:max_stories]:
            item_url = item_tmpl.format(id=story_id)
            try:
                item_resp = client.get(item_url, accept="application/json")
            except HttpError:
                continue
            if item_resp.status_code >= 400:
                continue
            story = json.loads(item_resp.text)
            parsed = story_to_item(story, source=self.source, keywords=keywords, min_score=min_score)
            if parsed:
                items.append(parsed)
        max_items = int(self.config.section("fetch").get("max_items_per_source", 20))
        return items[:max_items]


def story_to_item(
    story: dict,
    *,
    source: SourceConfig,
    keywords: list[str],
    min_score: int,
) -> RawItem | None:
    if not story or story.get("type") != "story" or story.get("dead") or story.get("deleted"):
        return None
    title = (story.get("title") or "").strip()
    if not title:
        return None
    score = int(story.get("score") or 0)
    if score < min_score:
        return None
    haystack = f"{title} {story.get('url') or ''}"
    matched = keyword_matches(haystack, keywords)
    if keywords and not matched:
        return None
    url = story.get("url") or f"https://news.ycombinator.com/item?id={story.get('id')}"
    published = None
    if story.get("time"):
        published = datetime.fromtimestamp(int(story["time"]), tz=timezone.utc)
    summary = f"Hacker News score {score}. Matched keywords: {', '.join(matched)}."
    return RawItem(
        source_id=source.id,
        source_name=source.name,
        source_type=source.type,
        url=url,
        title=title,
        summary=summary,
        content=summary,
        published_at=published,
        topics=list(source.topics),
        extra={
            "hn_id": story.get("id"),
            "hn_score": score,
            "hn_comments": story.get("descendants") or 0,
            "matched_keywords": matched,
            "hn_discussion": f"https://news.ycombinator.com/item?id={story.get('id')}",
        },
    )
