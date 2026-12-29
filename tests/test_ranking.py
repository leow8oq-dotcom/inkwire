from datetime import datetime, timedelta, timezone

from inkwire.models import StoredItem
from inkwire.pipeline.ranking import rank_items, recency_score, select_top
from inkwire.textutil import normalize_url


NOW = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)


def _item(**kwargs) -> StoredItem:
    defaults = dict(
        id=1,
        source_id="openai",
        source_name="OpenAI",
        source_type="rss",
        url="https://openai.com/x",
        canonical_url=normalize_url("https://openai.com/x"),
        title="OpenAI safety update",
        summary="A note on alignment",
        content="",
        published_at=NOW,
        fetched_at=NOW,
        content_hash="h",
        topics=["ai"],
        extra={},
        source_weight=1.2,
    )
    defaults.update(kwargs)
    defaults["canonical_url"] = normalize_url(defaults["url"])
    return StoredItem(**defaults)


def test_recent_official_source_outranks_old_hn():
    official = _item(id=1, source_weight=1.3, published_at=NOW - timedelta(hours=2), title="OpenAI model release")
    old_hn = _item(
        id=2,
        source_id="hn",
        source_type="hackernews",
        source_weight=0.9,
        published_at=NOW - timedelta(days=5),
        title="Random thread",
        extra={"hn_score": 80},
        url="https://news.ycombinator.com/item?id=2",
    )
    ranked = rank_items(
        [old_hn, official],
        weights={"source": 0.35, "recency": 0.30, "keyword": 0.20, "hn_points": 0.15},
        keywords=["OpenAI", "model"],
        half_life_hours=36,
        now=NOW,
    )
    assert ranked[0].item.id == 1
    assert ranked[0].score > ranked[1].score
    assert set(ranked[0].breakdown) >= {"source", "recency", "keyword", "hn_points", "total"}


def test_hn_points_and_keywords_raise_score():
    low = _item(id=1, extra={"hn_score": 10}, title="Claude agent notes", source_weight=0.9)
    high = _item(id=2, extra={"hn_score": 400}, title="Claude agent notes", source_weight=0.9, url="https://example.com/2")
    ranked = rank_items(
        [low, high],
        weights={"source": 0.35, "recency": 0.30, "keyword": 0.20, "hn_points": 0.15},
        keywords=["Claude", "agent"],
        now=NOW,
    )
    assert ranked[0].item.id == 2
    assert ranked[0].breakdown["keyword"] > 0
    assert ranked[0].breakdown["hn_points"] > ranked[1].breakdown["hn_points"]


def test_recency_half_life():
    assert recency_score(NOW, NOW, 36) == 1.0
    half = recency_score(NOW - timedelta(hours=36), NOW, 36)
    assert 0.49 < half < 0.51


def test_select_top_caps_at_max():
    items = [_item(id=i, url=f"https://example.com/{i}", title=f"Story {i}") for i in range(12)]
    ranked = rank_items(items, weights={}, keywords=[], now=NOW)
    picked = select_top(ranked, pick_min=5, pick_max=10)
    assert len(picked) == 10
