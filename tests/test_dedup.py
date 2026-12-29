from datetime import datetime, timezone

from inkwire.models import StoredItem
from inkwire.pipeline.dedup import dedup_items
from inkwire.textutil import normalize_url, title_similarity


def _item(id: int, url: str, title: str, content_hash: str = "") -> StoredItem:
    return StoredItem(
        id=id,
        source_id="openai",
        source_name="OpenAI",
        source_type="rss",
        url=url,
        canonical_url=normalize_url(url),
        title=title,
        summary="",
        content="",
        published_at=datetime.now(timezone.utc),
        fetched_at=datetime.now(timezone.utc),
        content_hash=content_hash or f"hash-{id}",
        topics=["ai"],
        extra={},
        source_weight=1.0,
    )


def test_normalize_url_strips_tracking_and_www():
    a = normalize_url("https://www.OpenAI.com/index/foo/?utm_source=x&utm_medium=y")
    b = normalize_url("https://openai.com/index/foo")
    assert a == b


def test_dedup_by_canonical_url_and_hash():
    items = [
        _item(1, "https://openai.com/index/foo?utm_source=rss", "Animating worlds", "aaa"),
        _item(2, "https://www.openai.com/index/foo/", "Animating worlds", "bbb"),
        _item(3, "https://example.com/other", "Different story", "aaa"),
    ]
    kept = dedup_items(items)
    assert [i.id for i in kept] == [1]


def test_dedup_by_title_similarity():
    items = [
        _item(1, "https://a.example/1", "OpenAI announces GPT-6.3 Astra for finance"),
        _item(2, "https://b.example/2", "OpenAI announces GPT-6.3 Astra for finance teams"),
        _item(3, "https://c.example/3", "DeepMind releases a new robotics dataset"),
    ]
    assert title_similarity(items[0].title, items[1].title) >= 0.88
    kept = dedup_items(items, title_threshold=0.88)
    assert [i.id for i in kept] == [1, 3]
