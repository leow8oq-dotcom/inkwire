"""SQLite storage for fetched items, content hashes, pipeline runs, and drafts."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from inkwire.models import DraftRecord, RawItem, StoredItem
from inkwire.textutil import content_hash, normalize_url, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    topics_json TEXT NOT NULL DEFAULT '[]',
    extra_json TEXT NOT NULL DEFAULT '{}',
    source_weight REAL NOT NULL DEFAULT 1.0
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    stats_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    post_en TEXT NOT NULL,
    post_zh TEXT NOT NULL,
    claims_json TEXT NOT NULL DEFAULT '[]',
    factcheck_json TEXT NOT NULL DEFAULT '{}',
    guardrail_json TEXT NOT NULL DEFAULT '{}',
    ranking_json TEXT NOT NULL DEFAULT '{}',
    source_url TEXT NOT NULL,
    source_title TEXT NOT NULL,
    source_name TEXT NOT NULL,
    is_finance INTEGER NOT NULL DEFAULT 0,
    edited INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(item_id) REFERENCES items(id)
);

CREATE INDEX IF NOT EXISTS idx_items_hash ON items(content_hash);
CREATE INDEX IF NOT EXISTS idx_drafts_run ON drafts(run_id);
CREATE INDEX IF NOT EXISTS idx_drafts_status ON drafts(status);
"""


def _dt(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def upsert_item(self, item: RawItem, source_weight: float) -> StoredItem:
        canonical = normalize_url(item.url)
        digest = content_hash(canonical, item.title, item.summary)
        fetched = utcnow()
        existing = self.conn.execute(
            "SELECT * FROM items WHERE canonical_url = ?", (canonical,)
        ).fetchone()
        payload = (
            item.source_id,
            item.source_name,
            item.source_type,
            item.url,
            canonical,
            item.title,
            item.summary,
            item.content or item.summary,
            _dt(item.published_at),
            fetched.isoformat(),
            digest,
            json.dumps(item.topics),
            json.dumps(item.extra),
            source_weight,
        )
        if existing:
            # Keep the longer grounded content if a later enrich pass fetched the article.
            old_content = existing["content"] or ""
            new_content = item.content or item.summary or ""
            content = new_content if len(new_content) >= len(old_content) else old_content
            self.conn.execute(
                """
                UPDATE items SET source_id=?, source_name=?, source_type=?, url=?, title=?,
                    summary=?, content=?, published_at=?, fetched_at=?, content_hash=?,
                    topics_json=?, extra_json=?, source_weight=?
                WHERE canonical_url=?
                """,
                (
                    item.source_id,
                    item.source_name,
                    item.source_type,
                    item.url,
                    item.title,
                    item.summary,
                    content,
                    _dt(item.published_at),
                    fetched.isoformat(),
                    digest,
                    json.dumps(item.topics),
                    json.dumps(item.extra),
                    source_weight,
                    canonical,
                ),
            )
            item_id = int(existing["id"])
        else:
            cur = self.conn.execute(
                """
                INSERT INTO items (
                    source_id, source_name, source_type, url, canonical_url, title, summary,
                    content, published_at, fetched_at, content_hash, topics_json, extra_json,
                    source_weight
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                payload,
            )
            item_id = int(cur.lastrowid)
        self.conn.commit()
        stored = self.get_item(item_id)
        assert stored is not None
        return stored

    def get_item(self, item_id: int) -> StoredItem | None:
        row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._row_to_item(row) if row else None

    def list_items_by_ids(self, ids: Iterable[int]) -> list[StoredItem]:
        ids = list(ids)
        if not ids:
            return []
        placeholders = ",".join("?" * len(ids))
        rows = self.conn.execute(
            f"SELECT * FROM items WHERE id IN ({placeholders})", ids
        ).fetchall()
        by_id = {int(r["id"]): self._row_to_item(r) for r in rows}
        return [by_id[i] for i in ids if i in by_id]

    def update_item_content(self, item_id: int, content: str) -> None:
        self.conn.execute("UPDATE items SET content = ? WHERE id = ?", (content, item_id))
        self.conn.commit()

    def start_run(self, run_id: str) -> None:
        self.conn.execute(
            "INSERT INTO runs (id, started_at, status) VALUES (?, ?, ?)",
            (run_id, utcnow().isoformat(), "running"),
        )
        self.conn.commit()

    def finish_run(self, run_id: str, status: str, stats: dict[str, Any]) -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at = ?, status = ?, stats_json = ? WHERE id = ?",
            (utcnow().isoformat(), status, json.dumps(stats), run_id),
        )
        self.conn.commit()

    def insert_draft(self, record: dict[str, Any]) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO drafts (
                run_id, item_id, created_at, status, post_en, post_zh, claims_json,
                factcheck_json, guardrail_json, ranking_json, source_url, source_title,
                source_name, is_finance, edited
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["run_id"],
                record["item_id"],
                record.get("created_at", utcnow().isoformat()),
                record.get("status", "pending"),
                record["post_en"],
                record["post_zh"],
                json.dumps(record.get("claims", []), ensure_ascii=False),
                json.dumps(record.get("factcheck", {}), ensure_ascii=False),
                json.dumps(record.get("guardrail", {}), ensure_ascii=False),
                json.dumps(record.get("ranking", {}), ensure_ascii=False),
                record["source_url"],
                record["source_title"],
                record["source_name"],
                1 if record.get("is_finance") else 0,
                1 if record.get("edited") else 0,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_drafts(
        self,
        *,
        run_id: str | None = None,
        status: str | None = None,
        limit: int = 200,
    ) -> list[DraftRecord]:
        sql = "SELECT * FROM drafts WHERE 1=1"
        params: list[Any] = []
        if run_id:
            sql += " AND run_id = ?"
            params.append(run_id)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [self._row_to_draft(r) for r in rows]

    def get_draft(self, draft_id: int) -> DraftRecord | None:
        row = self.conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        return self._row_to_draft(row) if row else None

    def latest_run_id(self) -> str | None:
        row = self.conn.execute(
            "SELECT id FROM runs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        return str(row["id"]) if row else None

    def update_draft_text(self, draft_id: int, post_en: str, post_zh: str) -> None:
        self.conn.execute(
            "UPDATE drafts SET post_en = ?, post_zh = ?, edited = 1 WHERE id = ?",
            (post_en, post_zh, draft_id),
        )
        self.conn.commit()

    def update_draft_status(self, draft_id: int, status: str) -> None:
        if status not in {"pending", "used", "rejected", "needs_review"}:
            raise ValueError(f"invalid status: {status}")
        self.conn.execute("UPDATE drafts SET status = ? WHERE id = ?", (status, draft_id))
        self.conn.commit()

    def _row_to_item(self, row: sqlite3.Row) -> StoredItem:
        return StoredItem(
            id=int(row["id"]),
            source_id=row["source_id"],
            source_name=row["source_name"],
            source_type=row["source_type"],
            url=row["url"],
            canonical_url=row["canonical_url"],
            title=row["title"],
            summary=row["summary"],
            content=row["content"],
            published_at=_parse_dt(row["published_at"]),
            fetched_at=_parse_dt(row["fetched_at"]) or utcnow(),
            content_hash=row["content_hash"],
            topics=json.loads(row["topics_json"] or "[]"),
            extra=json.loads(row["extra_json"] or "{}"),
            source_weight=float(row["source_weight"]),
        )

    def _row_to_draft(self, row: sqlite3.Row) -> DraftRecord:
        return DraftRecord(
            id=int(row["id"]),
            run_id=row["run_id"],
            item_id=int(row["item_id"]),
            created_at=_parse_dt(row["created_at"]) or utcnow(),
            status=row["status"],
            post_en=row["post_en"],
            post_zh=row["post_zh"],
            claims=json.loads(row["claims_json"] or "[]"),
            factcheck=json.loads(row["factcheck_json"] or "{}"),
            guardrail=json.loads(row["guardrail_json"] or "{}"),
            ranking=json.loads(row["ranking_json"] or "{}"),
            source_url=row["source_url"],
            source_title=row["source_title"],
            source_name=row["source_name"],
            is_finance=bool(row["is_finance"]),
            edited=bool(row["edited"]),
        )
