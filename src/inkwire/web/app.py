"""Local review UI. Bind to localhost. No posting, no analytics."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from inkwire.config import AppConfig
from inkwire.db import Database

WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))


def create_app(config: AppConfig) -> FastAPI:
    app = FastAPI(title="InkWire review", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")

    def db() -> Database:
        return Database(config.db_path)

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, status: str | None = None, run_id: str | None = None):
        store = db()
        try:
            latest = store.latest_run_id()
            selected_run = run_id or latest
            drafts = store.list_drafts(run_id=selected_run, status=status or None)
            return templates.TemplateResponse(
                request,
                "index.html",
                {
                    "drafts": drafts,
                    "status": status or "",
                    "run_id": selected_run or "",
                    "latest_run": latest or "",
                    "handle": config.user_handle,
                },
            )
        finally:
            store.close()

    @app.get("/drafts/{draft_id}", response_class=HTMLResponse)
    def draft_detail(request: Request, draft_id: int):
        store = db()
        try:
            draft = store.get_draft(draft_id)
            if not draft:
                raise HTTPException(404, "draft not found")
            item = store.get_item(draft.item_id)
            return templates.TemplateResponse(
                request,
                "draft.html",
                {"draft": draft, "item": item, "handle": config.user_handle},
            )
        finally:
            store.close()

    @app.post("/drafts/{draft_id}/edit")
    def edit_draft(draft_id: int, post_en: str = Form(...), post_zh: str = Form(...)):
        store = db()
        try:
            if not store.get_draft(draft_id):
                raise HTTPException(404, "draft not found")
            store.update_draft_text(draft_id, post_en, post_zh)
        finally:
            store.close()
        return RedirectResponse(url=f"/drafts/{draft_id}", status_code=303)

    @app.post("/drafts/{draft_id}/status")
    def set_status(draft_id: int, status: str = Form(...)):
        store = db()
        try:
            if not store.get_draft(draft_id):
                raise HTTPException(404, "draft not found")
            store.update_draft_status(draft_id, status)
        finally:
            store.close()
        return RedirectResponse(url=f"/drafts/{draft_id}", status_code=303)

    return app
