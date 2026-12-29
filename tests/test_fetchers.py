from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from inkwire.config import SourceConfig
from inkwire.fetchers.edgar import parse_edgar_atom, parse_submissions, resolve_tickers
from inkwire.fetchers.hackernews import HackerNewsFetcher, keyword_matches, story_to_item
from inkwire.fetchers.rss import RssFetcher, parse_rss_feed
from inkwire.http import MappingHttpClient
from conftest import read_fixture


def test_openai_rss_fixture(config):
    source = SourceConfig(id="openai", type="rss", name="OpenAI News", url="https://openai.com/news/rss.xml", topics=["ai"])
    items = parse_rss_feed(read_fixture("openai_news.xml"), source=source)
    assert len(items) >= 3
    assert items[0].title == "Animating worlds"
    assert items[0].url.startswith("https://openai.com/")
    assert "animations" in items[0].summary.lower() or "preview" in items[0].summary.lower()
    assert items[0].published_at is not None


def test_rss_fetcher_uses_http_client(config):
    source = SourceConfig(id="openai", type="rss", name="OpenAI News", url="https://openai.com/news/rss.xml", topics=["ai"])
    client = MappingHttpClient({"https://openai.com/news/rss.xml": read_fixture("openai_news.xml")})
    items = RssFetcher(source, config).fetch(client)
    assert client.calls == ["https://openai.com/news/rss.xml"]
    assert any("ChatGPT for Financial Services" in i.title for i in items)


def test_huggingface_and_mistral_and_google_fixtures():
    hf = SourceConfig(id="hf", type="rss", name="HF", url="https://huggingface.co/blog/feed.xml", topics=["ai"])
    mistral = SourceConfig(id="mistral", type="rss", name="Mistral", url="https://mistral.ai/news/rss", topics=["ai"])
    google = SourceConfig(id="google", type="rss", name="Google", url="https://blog.google/technology/ai/rss/", topics=["ai"])
    deepmind = SourceConfig(id="deepmind", type="rss", name="DeepMind", url="https://deepmind.google/blog/rss.xml", topics=["ai"])
    assert parse_rss_feed(read_fixture("huggingface_blog.xml"), source=hf)
    assert parse_rss_feed(read_fixture("mistral.xml"), source=mistral)[0].title.startswith("Mistral")
    assert parse_rss_feed(read_fixture("google_ai.xml"), source=google)
    assert parse_rss_feed(read_fixture("deepmind.xml"), source=deepmind)


def test_edgar_atom_fixture_and_watchlist_filter():
    source = SourceConfig(id="edgar", type="edgar", name="SEC", topics=["finance"])
    items = parse_edgar_atom(read_fixture("edgar_8k_atom.xml"), source=source)
    assert len(items) >= 4
    assert items[0].extra["cik"] == "0000862861"
    assert "8.01" in items[0].summary
    watched = [i for i in items if i.extra["cik"] == "0000320193"]
    assert watched == []  # recorded latest-8-K page did not include AAPL


def test_edgar_submissions_fixture_filters_8k():
    source = SourceConfig(id="edgar", type="edgar", name="SEC", topics=["finance"])
    payload = json.loads(read_fixture("edgar_submissions_aapl.json"))
    cutoff = datetime(2026, 1, 1, tzinfo=timezone.utc)
    items = parse_submissions(payload, source=source, forms={"8-K", "8-K/A"}, cutoff=cutoff, ticker="AAPL")
    assert items
    assert all(i.extra["form"].startswith("8-K") for i in items)
    assert all("AAPL" in i.title for i in items)
    assert items[0].url.startswith("https://www.sec.gov/Archives/edgar/data/320193/")
    # lookback window drops older filings
    recent_cutoff = datetime(2026, 12, 1, tzinfo=timezone.utc)
    recent = parse_submissions(payload, source=source, forms={"8-K"}, cutoff=recent_cutoff, ticker="AAPL")
    assert recent == []


def test_resolve_tickers_from_fixture():
    client = MappingHttpClient(
        {"https://www.sec.gov/files/company_tickers.json": read_fixture("company_tickers.json")}
    )
    mapping = resolve_tickers(client, "https://www.sec.gov/files/company_tickers.json", {"AAPL", "NVDA"})
    assert mapping["0000320193"] == "AAPL"
    assert mapping["0001045810"] == "NVDA"


def test_hackernews_keyword_filter_and_fixture(config):
    source = SourceConfig(id="hn", type="hackernews", name="HN", topics=["ai", "finance"])
    stories = json.loads(read_fixture("hn_items.json"))
    keywords = [k.lower() for k in config.section("hackernews")["keywords"]]
    kept = [
        story_to_item(story, source=source, keywords=keywords, min_score=40)
        for story in stories
    ]
    kept = [k for k in kept if k]
    assert any("Claude" in i.title for i in kept)
    # "AI" must not match unrelated titles such as "Claymation"
    assert not any(i.title.startswith("Claymation") for i in kept)
    assert keyword_matches("Removing a fraud prevention test from Claude", ["Claude", "AI"]) == ["Claude"]
    assert keyword_matches("Claymation with Three.js", ["AI"]) == []

    config.raw["hackernews"]["max_stories"] = 8
    mapping = {
        "https://hacker-news.firebaseio.com/v0/topstories.json": read_fixture("hn_topstories.json"),
    }
    for story in stories:
        mapping[f"https://hacker-news.firebaseio.com/v0/item/{story['id']}.json"] = json.dumps(story)
    client = MappingHttpClient(mapping)
    items = HackerNewsFetcher(source, config).fetch(client)
    assert items
    assert all(i.extra.get("hn_score", 0) >= 40 for i in items)
