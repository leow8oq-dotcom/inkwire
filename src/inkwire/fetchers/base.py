from __future__ import annotations

from typing import Protocol

from inkwire.config import AppConfig, SourceConfig
from inkwire.http import HttpClient
from inkwire.models import RawItem


class Fetcher(Protocol):
    source: SourceConfig

    def fetch(self, client: HttpClient) -> list[RawItem]: ...


def build_fetcher(source: SourceConfig, config: AppConfig) -> Fetcher:
    if source.type == "rss":
        from inkwire.fetchers.rss import RssFetcher

        return RssFetcher(source, config)
    if source.type == "edgar":
        from inkwire.fetchers.edgar import EdgarFetcher

        return EdgarFetcher(source, config)
    if source.type == "hackernews":
        from inkwire.fetchers.hackernews import HackerNewsFetcher

        return HackerNewsFetcher(source, config)
    raise ValueError(f"unknown source type {source.type!r} for {source.id}")
