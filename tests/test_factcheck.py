from inkwire.pipeline.factcheck import fact_check_draft
from inkwire.textutil import extract_numbers, number_appears_in


SOURCE = """
Hugging Face reports LFM3 runs up to 4.5x faster on laptops.
The model uses 2 drafters and was released on 21 Dec 2026.
Revenue was $1,200 million in the filing.
"""


def test_extract_numbers_skips_urls():
    text = "See https://example.com/2026/foo and the 4.5x speedup with 2 drafters."
    nums = extract_numbers(text)
    assert "4.5" in nums or any(n.startswith("4.5") for n in nums)
    assert "2" in nums
    assert "2026" not in nums


def test_number_normalisation_matches_commas_and_currency():
    assert number_appears_in("1200", SOURCE)
    assert number_appears_in("$1,200", SOURCE)
    assert number_appears_in("4.5", SOURCE)


def test_fact_check_passes_when_numbers_are_in_source():
    result = fact_check_draft(
        post_en="LFM3 is up to 4.5x faster with 2 drafters. https://huggingface.co/blog/x",
        post_zh="LFM3 最快提升 4.5 倍。https://huggingface.co/blog/x",
        source_text=SOURCE,
        claims=[{"text": "4.5x faster", "source_url": "https://huggingface.co/blog/x", "quote": ""}],
    )
    assert result.ok
    assert result.missing_numbers == []


def test_fact_check_flags_invented_numbers():
    result = fact_check_draft(
        post_en="LFM3 is 9.9x faster and revenue hit $8,888. https://example.com",
        post_zh="收入达到 8888。",
        source_text=SOURCE,
        claims=[{"text": "speed", "source_url": "https://example.com"}],
    )
    assert not result.ok
    assert result.missing_numbers


def test_fact_check_flags_long_quotes_and_missing_claims():
    long_quote = " ".join(["word"] * 30)
    result = fact_check_draft(
        post_en="Short summary https://example.com",
        post_zh="摘要",
        source_text=SOURCE,
        claims=[{"text": "x", "source_url": "https://example.com", "quote": long_quote}],
        max_quote_words=25,
    )
    assert not result.ok
    assert result.long_quotes

    empty = fact_check_draft(
        post_en="Short summary",
        post_zh="摘要",
        source_text=SOURCE,
        claims=[],
    )
    assert not empty.ok
