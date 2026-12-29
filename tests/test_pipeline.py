import json

from inkwire.http import MappingHttpClient
from inkwire.pipeline.run import run_pipeline
from conftest import read_fixture


def test_pipeline_dry_run_with_fixtures(config):
    # Keep the fixture run small and offline.
    for source in config.sources:
        source.enabled = source.id in {"openai", "edgar", "hackernews"}
    config.raw["fetch"]["enrich_selected_articles"] = False
    config.raw["edgar"]["lookback_days"] = 400
    config.raw["ranking"]["pick_min"] = 1
    config.raw["ranking"]["pick_max"] = 5
    config.raw["hackernews"]["max_stories"] = 8

    stories = json.loads(read_fixture("hn_items.json"))
    mapping = {
        "https://openai.com/news/rss.xml": read_fixture("openai_news.xml"),
        "https://www.sec.gov/files/company_tickers.json": read_fixture("company_tickers.json"),
        "https://data.sec.gov/submissions/CIK0000320193.json": read_fixture("edgar_submissions_aapl.json"),
        "https://hacker-news.firebaseio.com/v0/topstories.json": read_fixture("hn_topstories.json"),
    }
    # Other watchlist CIKs: return empty recent filings so the fetcher stays offline.
    empty = {
        "cik": "0000000000",
        "name": "Empty",
        "tickers": [],
        "filings": {"recent": {"form": [], "filingDate": [], "accessionNumber": [], "primaryDocument": [], "items": []}},
    }
    tickers = json.loads(read_fixture("company_tickers.json"))
    for row in tickers.values():
        cik = str(row["cik_str"]).zfill(10)
        url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        mapping.setdefault(url, json.dumps(empty if row["ticker"] != "AAPL" else json.loads(read_fixture("edgar_submissions_aapl.json"))))
    mapping["https://data.sec.gov/submissions/CIK0000320193.json"] = read_fixture("edgar_submissions_aapl.json")
    for story in stories:
        mapping[f"https://hacker-news.firebaseio.com/v0/item/{story['id']}.json"] = json.dumps(story)

    stats = run_pipeline(config, client=MappingHttpClient(mapping), mock_llm=True, skip_enrich=True)
    assert stats["drafts"] >= 1
    markdown = config.drafts_dir / stats["markdown"].split("/")[-1]
    # write_daily_markdown uses today's date; just glob the drafts dir
    files = list(config.drafts_dir.glob("*.md"))
    assert files
    text = files[0].read_text(encoding="utf-8")
    assert "InkWire drafts" in text
    assert "never posts to X" in text
    assert "English" in text
