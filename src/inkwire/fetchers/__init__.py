"""Pluggable source fetchers. Add a type in config and register it here."""

from inkwire.fetchers.base import Fetcher, build_fetcher
from inkwire.fetchers.edgar import EdgarFetcher, parse_edgar_atom
from inkwire.fetchers.hackernews import HackerNewsFetcher
from inkwire.fetchers.rss import RssFetcher

__all__ = [
    "Fetcher",
    "build_fetcher",
    "RssFetcher",
    "EdgarFetcher",
    "HackerNewsFetcher",
    "parse_edgar_atom",
]
