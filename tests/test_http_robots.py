from inkwire.http import RobotsRules
from conftest import read_fixture


def test_sec_robots_disallows_cgi_bin_atom_feed():
    rules = RobotsRules.parse(read_fixture("robots_sec.txt"), user_agent="InkWire/0.1")
    atom = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&output=atom"
    archive = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000024/aapl-20261102.htm"
    tickers = "https://www.sec.gov/files/company_tickers.json"
    assert rules.can_fetch("InkWire/0.1", atom) is False
    assert rules.can_fetch("InkWire/0.1", archive) is True
    assert rules.can_fetch("InkWire/0.1", tickers) is True


def test_openai_robots_allows_news_rss():
    rules = RobotsRules.parse(read_fixture("robots_openai.txt"), user_agent="InkWire/0.1")
    assert rules.can_fetch("InkWire/0.1", "https://openai.com/news/rss.xml")


def test_hn_robots_crawl_delay():
    rules = RobotsRules.parse(read_fixture("robots_hn.txt"), user_agent="InkWire/0.1")
    assert rules.crawl_delay("InkWire/0.1") == 30
    assert rules.can_fetch("InkWire/0.1", "https://news.ycombinator.com/item?id=1")


def test_hn_firebase_robots_allows_json_api():
    rules = RobotsRules.parse(read_fixture("robots_hn_firebase.txt"), user_agent="InkWire/0.1")
    assert rules.can_fetch("InkWire/0.1", "https://hacker-news.firebaseio.com/v0/topstories.json")
    assert rules.can_fetch("InkWire/0.1", "https://hacker-news.firebaseio.com/v0/item/1.json")
    assert rules.can_fetch("InkWire/0.1", "https://hacker-news.firebaseio.com/") is False
