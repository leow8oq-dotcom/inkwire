"""Write the daily Markdown file Joseph copies from. Drafts only; nothing is posted."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from inkwire.models import DraftRecord


def write_daily_markdown(
    drafts: list[DraftRecord],
    *,
    drafts_dir: Path,
    timezone_name: str = "Asia/Singapore",
    run_id: str,
    handle: str = "",
) -> Path:
    drafts_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(ZoneInfo(timezone_name))
    path = drafts_dir / f"{now.strftime('%Y-%m-%d')}.md"
    lines = [
        f"# InkWire drafts — {now.strftime('%Y-%m-%d')}",
        "",
        f"- Run: `{run_id}`",
        f"- Generated: {now.isoformat(timespec='seconds')} ({timezone_name})",
        f"- Intended poster: @{handle}" if handle else "- Intended poster: local user",
        "- Status: drafts only. Copy by hand. InkWire never posts to X.",
        "",
    ]
    if not drafts:
        lines.append("_No drafts generated in this run._")
        lines.append("")
    for i, draft in enumerate(drafts, start=1):
        flag = ""
        if draft.status == "needs_review":
            flag = " ⚠️ needs review"
        lines.extend(
            [
                f"## {i}. {draft.source_title}{flag}",
                "",
                f"- Source: {draft.source_name}",
                f"- URL: {draft.source_url}",
                f"- Status: `{draft.status}`",
                f"- Score: {draft.ranking.get('total', '')}",
                f"- Ranking: source={draft.ranking.get('source')} recency={draft.ranking.get('recency')} keyword={draft.ranking.get('keyword')} hn={draft.ranking.get('hn_points')}",
                "",
                "### English",
                "",
                draft.post_en,
                "",
                f"Characters: {len(draft.post_en)} / 280",
                "",
                "### 简体中文",
                "",
                draft.post_zh,
                "",
                "### Claims",
                "",
            ]
        )
        for claim in draft.claims:
            quote = f" — quote: “{claim.get('quote')}”" if claim.get("quote") else ""
            lines.append(f"- {claim.get('text')} ({claim.get('source_url')}){quote}")
        lines.append("")
        if not draft.factcheck.get("ok", True):
            lines.append("### Fact-check flags")
            lines.append("")
            for detail in draft.factcheck.get("details") or []:
                lines.append(f"- {detail}")
            lines.append("")
        if not draft.guardrail.get("ok", True):
            lines.append("### Guardrail flags")
            lines.append("")
            for detail in draft.guardrail.get("details") or []:
                lines.append(f"- {detail}")
            lines.append("")
        lines.append("---")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
