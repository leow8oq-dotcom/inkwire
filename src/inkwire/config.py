"""Load YAML config and overlay environment variables. Secrets never live in YAML."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT / "config" / "default.yaml"


def _as_path(value: str | Path, root: Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    return path


@dataclass
class SourceConfig:
    id: str
    type: str
    name: str
    weight: float = 1.0
    topics: list[str] = field(default_factory=list)
    enabled: bool = True
    url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class AppConfig:
    raw: dict[str, Any]
    root: Path
    config_path: Path
    contact_email: str
    user_handle: str
    timezone: str
    data_dir: Path
    db_path: Path
    drafts_dir: Path
    sources: list[SourceConfig]
    llm_provider: str
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    embeddings_enabled: bool

    def section(self, name: str) -> dict[str, Any]:
        value = self.raw.get(name, {})
        return value if isinstance(value, dict) else {}

    @property
    def user_agent(self) -> str:
        product = self.section("http").get(
            "user_agent_product", "InkWire/0.1 (personal local news digest; drafts only)"
        )
        email = self.contact_email or "unset@example.com"
        return f"{product}; contact: {email}"


def load_config(config_path: str | Path | None = None, *, load_env: bool = True) -> AppConfig:
    if load_env:
        load_dotenv(ROOT / ".env")
        load_dotenv()

    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    app = raw.get("app", {})
    root = ROOT
    contact = os.getenv("INKWIRE_CONTACT_EMAIL") or app.get("contact_email") or ""
    provider = (os.getenv("INKWIRE_LLM_PROVIDER") or "mock").strip().lower()
    embeddings = os.getenv("INKWIRE_EMBEDDINGS", "0").strip() in {"1", "true", "yes"}

    sources: list[SourceConfig] = []
    for row in raw.get("sources", []):
        sources.append(
            SourceConfig(
                id=row["id"],
                type=row["type"],
                name=row.get("name", row["id"]),
                weight=float(row.get("weight", 1.0)),
                topics=list(row.get("topics") or []),
                enabled=bool(row.get("enabled", True)),
                url=row.get("url", ""),
                extra={k: v for k, v in row.items() if k not in {"id", "type", "name", "weight", "topics", "enabled", "url"}},
            )
        )

    data_dir = _as_path(app.get("data_dir", "data"), root)
    return AppConfig(
        raw=raw,
        root=root,
        config_path=path,
        contact_email=contact,
        user_handle=app.get("user_handle", ""),
        timezone=app.get("timezone", "Asia/Singapore"),
        data_dir=data_dir,
        db_path=_as_path(app.get("db_path", "data/inkwire.db"), root),
        drafts_dir=_as_path(app.get("drafts_dir", "output/drafts"), root),
        sources=sources,
        llm_provider=provider,
        llm_api_key=os.getenv("INKWIRE_LLM_API_KEY", ""),
        llm_base_url=os.getenv("INKWIRE_LLM_BASE_URL", "https://api.x.ai/v1"),
        llm_model=os.getenv("INKWIRE_LLM_MODEL", "grok-4"),
        embeddings_enabled=embeddings,
    )
