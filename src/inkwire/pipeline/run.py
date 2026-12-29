"""End-to-end daily pipeline: fetch → store → dedup → rank → draft → check → write."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from inkwire.config import AppConfig
from inkwire.db import Database
from inkwire.fetchers.base import build_fetcher
from inkwire.fetchers.edgar import enrich_filing_text
from inkwire.http import HttpClient, HttpError, PoliteHttpClient
from inkwire.llm.base import build_provider
from inkwire.models import DraftRecord, RawItem, StoredItem
from inkwire.output.markdown import write_daily_markdown
from inkwire.pipeline.dedup import dedup_items
from inkwire.pipeline.drafting import generate_draft
from inkwire.pipeline.factcheck import fact_check_draft
from inkwire.pipeline.guardrails import check_advice
from inkwire.pipeline.ranking import rank_items, select_top
from inkwire.textutil import html_to_text, utcnow

log = logging.getLogger("inkwire")


def run_pipeline(
    config: AppConfig,
    *,
    client: HttpClient | None = None,
    mock_llm: bool = False,
    skip_enrich: bool = False,
) -> dict[str, Any]:
    owns_client = client is None
    http: HttpClient = client or PoliteHttpClient(config)
    db = Database(config.db_path)
    run_id = datetime.now(ZoneInfo(config.timezone)).strftime("%Y%m%d-%H%M%S")
    db.start_run(run_id)
    stats: dict[str, Any] = {"fetched": 0, "stored": 0, "deduped": 0, "selected": 0, "drafts": 0, "errors": []}

    try:
        stored = _fetch_and_store(config, http, db, stats)
        stats["stored"] = len(stored)

        dedup_cfg = config.section("dedup")
        unique = dedup_items(
            stored,
            title_threshold=float(dedup_cfg.get("title_similarity_threshold", 0.88)),
        )
        stats["deduped"] = len(unique)

        rank_cfg = config.section("ranking")
        ranked = rank_items(
            unique,
            weights=rank_cfg.get("weights") or {},
            keywords=list(rank_cfg.get("keywords") or []),
            half_life_hours=float(rank_cfg.get("recency_half_life_hours", 36)),
        )
        selected = select_top(
            ranked,
            pick_min=int(rank_cfg.get("pick_min", 5)),
            pick_max=int(rank_cfg.get("pick_max", 10)),
        )
        stats["selected"] = len(selected)

        fetch_cfg = config.section("fetch")
        if fetch_cfg.get("enrich_selected_articles", True) and not skip_enrich:
            for row in selected:
                _enrich_item(config, http, db, row.item)

        # Reload selected items so drafting sees enriched source text.
        selected_ids = [row.item.id for row in selected]
        reloaded = {item.id: item for item in db.list_items_by_ids(selected_ids)}
        for row in selected:
            if row.item.id in reloaded:
                row.item = reloaded[row.item.id]

        provider = build_provider(config, force_mock=mock_llm)
        draft_cfg = config.section("drafting")
        phrases = list(config.section("guardrails").get("advice_phrases") or [])
        draft_ids: list[int] = []

        for row in selected:
            item = row.item
            try:
                payload = generate_draft(
                    item,
                    provider,
                    max_english_chars=int(draft_cfg.get("max_english_chars", 280)),
                    max_quote_words=int(draft_cfg.get("max_quote_words", 25)),
                    disclaimer_en=draft_cfg.get("finance_disclaimer_en", "Not investment advice."),
                    disclaimer_zh=draft_cfg.get("finance_disclaimer_zh", "本文不构成投资建议。"),
                )
            except Exception as exc:  # noqa: BLE001 — keep the daily run going
                stats["errors"].append(f"draft {item.url}: {exc}")
                log.exception("draft failed for %s", item.url)
                continue

            claims = [asdict(c) for c in payload.claims]
            fact = fact_check_draft(
                post_en=payload.post_en,
                post_zh=payload.post_zh,
                source_text=item.text_for_grounding,
                claims=claims,
                max_quote_words=int(draft_cfg.get("max_quote_words", 25)),
            )
            guard = check_advice(payload.post_en, payload.post_zh, phrases)
            status = "pending" if fact.ok and guard.ok else "needs_review"
            draft_id = db.insert_draft(
                {
                    "run_id": run_id,
                    "item_id": item.id,
                    "status": status,
                    "post_en": payload.post_en,
                    "post_zh": payload.post_zh,
                    "claims": claims,
                    "factcheck": {
                        "ok": fact.ok,
                        "missing_numbers": fact.missing_numbers,
                        "long_quotes": fact.long_quotes,
                        "details": fact.details,
                    },
                    "guardrail": {
                        "ok": guard.ok,
                        "flagged_phrases": guard.flagged_phrases,
                        "details": guard.details,
                    },
                    "ranking": row.breakdown | {"total": row.score},
                    "source_url": item.url,
                    "source_title": item.title,
                    "source_name": item.source_name,
                    "is_finance": payload.is_finance,
                }
            )
            draft_ids.append(draft_id)

        drafts = [d for d in (db.get_draft(i) for i in draft_ids) if d]
        stats["drafts"] = len(drafts)
        md_path = write_daily_markdown(
            drafts,
            drafts_dir=config.drafts_dir,
            timezone_name=config.timezone,
            run_id=run_id,
            handle=config.user_handle,
        )
        stats["markdown"] = str(md_path)
        db.finish_run(run_id, "ok", stats)
        stats["run_id"] = run_id
        return stats
    except Exception:
        db.finish_run(run_id, "error", stats)
        raise
    finally:
        db.close()
        if owns_client and isinstance(http, PoliteHttpClient):
            http.close()


def _fetch_and_store(
    config: AppConfig,
    http: HttpClient,
    db: Database,
    stats: dict[str, Any],
) -> list[StoredItem]:
    stored: list[StoredItem] = []
    seen_ids: set[int] = set()
    for source in config.sources:
        if not source.enabled:
            continue
        try:
            fetcher = build_fetcher(source, config)
            items = fetcher.fetch(http)
        except Exception as exc:  # noqa: BLE001
            msg = f"fetch {source.id}: {exc}"
            stats["errors"].append(msg)
            log.warning(msg)
            continue
        stats["fetched"] += len(items)
        for raw in items:
            item = db.upsert_item(raw, source.weight)
            if item.id not in seen_ids:
                stored.append(item)
                seen_ids.add(item.id)
    return stored


def _enrich_item(config: AppConfig, http: HttpClient, db: Database, item: StoredItem) -> None:
    max_chars = int(config.section("fetch").get("max_article_chars", 8000))
    raw = RawItem(
        source_id=item.source_id,
        source_name=item.source_name,
        source_type=item.source_type,
        url=item.url,
        title=item.title,
        summary=item.summary,
        content=item.content,
        published_at=item.published_at,
        topics=item.topics,
        extra=item.extra,
    )
    try:
        if item.source_type == "edgar":
            text = enrich_filing_text(http, raw, max_chars)
        else:
            response = http.get(item.url, accept="text/html,application/xhtml+xml")
            if response.status_code >= 400:
                return
            text = html_to_text(response.text, max_chars=max_chars)
        if text and len(text) > len(item.content or ""):
            db.update_item_content(item.id, text)
    except HttpError as exc:
        log.info("skip enrich %s: %s", item.url, exc)
