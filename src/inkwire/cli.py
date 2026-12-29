"""CLI: run the daily pipeline, open the review UI, list drafts."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from inkwire.config import load_config
from inkwire.db import Database
from inkwire.pipeline.run import run_pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="inkwire",
        description="InkWire drafts bilingual X posts from AI and finance news. It never posts.",
    )
    parser.add_argument("--config", default=None, help="Path to YAML config")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Fetch, rank, and write today's drafts")
    run_p.add_argument("--dry-run", action="store_true", help="Use the mock LLM (no API key)")
    run_p.add_argument("--mock-llm", action="store_true", help="Same as --dry-run")
    run_p.add_argument("--skip-enrich", action="store_true", help="Do not fetch article pages")
    run_p.add_argument("-v", "--verbose", action="store_true")

    review_p = sub.add_parser("review", help="Start the local review UI")
    review_p.add_argument("--host", default="127.0.0.1")
    review_p.add_argument("--port", type=int, default=8765)

    sub.add_parser("drafts", help="Print the latest drafts as JSON")
    sub.add_parser("sources", help="List configured sources")

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if getattr(args, "verbose", False) else logging.INFO,
        format="%(levelname)s %(message)s",
    )
    config = load_config(args.config)

    if args.command == "run":
        mock = bool(args.dry_run or args.mock_llm or config.llm_provider == "mock")
        stats = run_pipeline(config, mock_llm=mock, skip_enrich=args.skip_enrich)
        print(json.dumps(stats, indent=2, ensure_ascii=False))
        if stats.get("errors"):
            print("Completed with source errors:", file=sys.stderr)
            for err in stats["errors"]:
                print(f"  - {err}", file=sys.stderr)
        return 0

    if args.command == "review":
        import uvicorn

        from inkwire.web.app import create_app

        uvicorn.run(create_app(config), host=args.host, port=args.port, log_level="info")
        return 0

    if args.command == "drafts":
        db = Database(config.db_path)
        try:
            run_id = db.latest_run_id()
            drafts = db.list_drafts(run_id=run_id) if run_id else []
            print(
                json.dumps(
                    [
                        {
                            "id": d.id,
                            "status": d.status,
                            "title": d.source_title,
                            "post_en": d.post_en,
                            "post_zh": d.post_zh,
                            "url": d.source_url,
                        }
                        for d in drafts
                    ],
                    indent=2,
                    ensure_ascii=False,
                )
            )
        finally:
            db.close()
        return 0

    if args.command == "sources":
        for source in config.sources:
            flag = "on " if source.enabled else "off"
            print(f"[{flag}] {source.id:16} {source.type:12} {source.name} {source.url}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
