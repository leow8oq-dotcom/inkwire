from __future__ import annotations

from pathlib import Path

import pytest

from inkwire.config import load_config

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("INKWIRE_LLM_PROVIDER", "mock")
    monkeypatch.setenv("INKWIRE_CONTACT_EMAIL", "inkwire-tests@example.com")
    cfg = load_config(load_env=False)
    cfg.contact_email = "inkwire-tests@example.com"
    cfg.llm_provider = "mock"
    cfg.data_dir = tmp_path / "data"
    cfg.db_path = tmp_path / "data" / "inkwire.db"
    cfg.drafts_dir = tmp_path / "drafts"
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    cfg.drafts_dir.mkdir(parents=True, exist_ok=True)
    return cfg


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")
