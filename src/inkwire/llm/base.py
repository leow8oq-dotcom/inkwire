"""Pluggable LLM interface. Providers only see fetched source text."""

from __future__ import annotations

from typing import Protocol

from inkwire.config import AppConfig


class LLMProvider(Protocol):
    name: str

    def complete_json(self, *, system: str, user: str) -> dict: ...


def build_provider(config: AppConfig, *, force_mock: bool = False) -> LLMProvider:
    provider = "mock" if force_mock else config.llm_provider
    if provider in {"mock", "dry-run", "dry_run"}:
        from inkwire.llm.mock import MockLLM

        return MockLLM()
    if provider in {"openai", "xai", "openai_compatible", "openai-compatible"}:
        from inkwire.llm.openai_compat import OpenAICompatLLM

        if not config.llm_api_key:
            raise RuntimeError(
                "INKWIRE_LLM_API_KEY is empty. Set it in .env or run with --mock-llm / --dry-run."
            )
        return OpenAICompatLLM(
            api_key=config.llm_api_key,
            base_url=config.llm_base_url,
            model=config.llm_model,
            provider_name=provider,
        )
    raise ValueError(f"unknown LLM provider: {provider}")
