from inkwire.pipeline.drafting import SYSTEM_PROMPT
from inkwire.pipeline.guardrails import check_advice, ensure_disclaimer, looks_like_finance

PHRASES = [
    "buy",
    "sell",
    "buying",
    "selling",
    "price target",
    "target price",
    "建议买入",
    "目标价",
    "买入",
    "卖出",
]


def test_prompt_forbids_investment_advice():
    lowered = SYSTEM_PROMPT.lower()
    assert "never recommend buying" in lowered
    assert "price target" in lowered
    assert "source_text" in lowered


def test_flags_english_advice_phrases():
    result = check_advice("Investors should buy AAPL now.", "摘要", PHRASES)
    assert not result.ok
    assert "buy" in result.flagged_phrases


def test_flags_chinese_advice_phrases():
    result = check_advice("Apple filed an 8-K.", "建议买入，目标价 200。", PHRASES)
    assert not result.ok
    assert "建议买入" in result.flagged_phrases
    assert "目标价" in result.flagged_phrases


def test_does_not_flag_buyback_or_neutral_filing_language():
    result = check_advice(
        "Apple disclosed a share buyback authorization in an 8-K. Not investment advice.",
        "苹果在 8-K 中披露回购授权。本文不构成投资建议。",
        PHRASES,
    )
    assert result.ok


def test_sell_as_whole_word():
    flagged = check_advice("Time to sell the stock.", "摘要", PHRASES)
    assert "sell" in flagged.flagged_phrases
    clean = check_advice("The seller delivered the chips.", "卖方交付芯片。", PHRASES)
    assert clean.ok


def test_finance_disclaimer_is_appended():
    en, zh = ensure_disclaimer(
        "Apple filed an 8-K. https://www.sec.gov/x",
        "苹果提交了 8-K。https://www.sec.gov/x",
        "Not investment advice.",
        "本文不构成投资建议。",
        280,
    )
    assert "Not investment advice." in en
    assert "本文不构成投资建议。" in zh
    assert len(en) <= 280
    assert looks_like_finance(["finance"], "8-K - Apple", "edgar")
    assert not looks_like_finance(["ai", "finance"], "Removing a fraud prevention test from Claude", "hackernews")
    assert looks_like_finance(["ai", "finance"], "Bitcoin ETF sees record inflow", "hackernews")
    assert not looks_like_finance(
        ["ai"],
        "Dedicated cryptanalysis safeguards for Gemini",
        "rss",
        "Preventing the use of Gemini for breaking widely used cryptographic schemes",
    )
