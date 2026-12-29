"""Polite HTTP client: descriptive User-Agent, robots.txt, and per-host rate limits."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from inkwire.config import AppConfig


class HttpError(RuntimeError):
    pass


@dataclass
class HttpResponse:
    url: str
    status_code: int
    text: str
    content: bytes
    headers: dict[str, str]


class HttpClient(Protocol):
    def get(self, url: str, *, accept: str | None = None) -> HttpResponse: ...


class PoliteHttpClient:
    """Live HTTP client used by every fetcher.

    SEC fair access asks for a declared User-Agent with a contact address and
    fewer than 10 requests per second. We default to about 2 req/s per host.
    """

    def __init__(self, config: AppConfig, *, transport: httpx.BaseTransport | None = None):
        http_cfg = config.section("http")
        self.config = config
        self.timeout = float(http_cfg.get("timeout_seconds", 25))
        self.default_interval = float(http_cfg.get("default_min_interval_seconds", 0.5))
        self.sec_interval = float(http_cfg.get("sec_min_interval_seconds", 0.5))
        self.respect_robots = bool(http_cfg.get("respect_robots_txt", True))
        self.user_agent = config.user_agent
        self._last_request_at: dict[str, float] = {}
        self._robots: dict[str, RobotsRules | None] = {}
        self._client = httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers={"User-Agent": self.user_agent},
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PoliteHttpClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def get(self, url: str, *, accept: str | None = None) -> HttpResponse:
        if self.respect_robots and not self.allowed(url):
            raise HttpError(f"robots.txt disallows {url}")
        self._throttle(url)
        headers = {"User-Agent": self.user_agent}
        if accept:
            headers["Accept"] = accept
        try:
            response = self._client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise HttpError(f"GET {url} failed: {exc}") from exc
        return HttpResponse(
            url=str(response.url),
            status_code=response.status_code,
            text=response.text,
            content=response.content,
            headers={k.lower(): v for k, v in response.headers.items()},
        )

    def allowed(self, url: str) -> bool:
        parser = self._robots_for(url)
        if parser is None:
            return True
        return parser.can_fetch(self.user_agent, url)

    def crawl_delay(self, url: str) -> float | None:
        parser = self._robots_for(url)
        if parser is None:
            return None
        delay = parser.crawl_delay(self.user_agent)
        return float(delay) if delay is not None else None

    def _host(self, url: str) -> str:
        return urlsplit(url).netloc.lower()

    def _interval_for(self, url: str) -> float:
        host = self._host(url)
        interval = self.default_interval
        if host.endswith("sec.gov"):
            interval = max(interval, self.sec_interval)
        delay = self.crawl_delay(url) if self.respect_robots else None
        if delay:
            interval = max(interval, delay)
        return interval

    def _throttle(self, url: str, *, skip_robots: bool = False) -> None:
        host = self._host(url)
        interval = self.default_interval if skip_robots else self._interval_for(url)
        if not skip_robots and self._host(url).endswith("sec.gov"):
            interval = max(interval, self.sec_interval)
        last = self._last_request_at.get(host)
        now = time.monotonic()
        if last is not None:
            wait = interval - (now - last)
            if wait > 0:
                time.sleep(wait)
        self._last_request_at[host] = time.monotonic()

    def _robots_for(self, url: str) -> RobotsRules | None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        robots_url = f"{origin}/robots.txt"
        try:
            # robots.txt itself is fetched without a recursive robots check.
            self._throttle(robots_url, skip_robots=True)
            response = self._client.get(robots_url, headers={"User-Agent": self.user_agent})
            if response.status_code == 404:
                self._robots[origin] = None
                return None
            if response.status_code >= 400:
                # Fail open on robots fetch errors so a transient 500 does not
                # halt the daily run; the User-Agent and rate limit still apply.
                self._robots[origin] = None
                return None
            rules = RobotsRules.parse(response.text, user_agent=self.user_agent)
            self._robots[origin] = rules
            return rules
        except httpx.HTTPError:
            self._robots[origin] = None
            return None


class RobotsRules:
    """Lenient robots.txt parser.

    Python's stdlib parser drops rules that appear after a blank line, which is
    exactly how sec.gov writes `Disallow: /cgi-bin`. We keep those rules and
    apply longest-match Allow/Disallow, which is the usual crawler behaviour.
    """

    def __init__(self, rules: list[tuple[bool, str]], crawl_delay: float | None):
        self.rules = rules
        self._crawl_delay = crawl_delay

    @classmethod
    def parse(cls, text: str, user_agent: str) -> RobotsRules:
        ua = user_agent.lower()
        groups: list[tuple[list[str], list[tuple[bool, str]], float | None]] = []
        agents: list[str] = []
        rules: list[tuple[bool, str]] = []
        delay: float | None = None
        started = False

        def flush() -> None:
            nonlocal agents, rules, delay, started
            if started:
                groups.append((agents, rules, delay))
            agents, rules, delay, started = [], [], None, False

        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            key = key.strip().lower()
            value = value.strip()
            if key == "user-agent":
                if started and rules:
                    flush()
                agents.append(value.lower())
                started = True
            elif key in {"allow", "disallow"}:
                started = True
                if value:
                    rules.append((key == "allow", value))
            elif key == "crawl-delay":
                started = True
                try:
                    delay = float(value)
                except ValueError:
                    pass
        flush()

        chosen_rules: list[tuple[bool, str]] = []
        chosen_delay: float | None = None
        star_rules: list[tuple[bool, str]] = []
        star_delay: float | None = None
        for group_agents, group_rules, group_delay in groups:
            if any(a != "*" and a in ua for a in group_agents):
                chosen_rules = group_rules
                chosen_delay = group_delay
                break
            if "*" in group_agents:
                star_rules = group_rules
                star_delay = group_delay
        if not chosen_rules:
            chosen_rules = star_rules
            chosen_delay = star_delay
        return cls(chosen_rules, chosen_delay)

    def can_fetch(self, user_agent: str, url: str) -> bool:
        path = urlsplit(url).path or "/"
        query = urlsplit(url).query
        target = path + (("?" + query) if query else "")
        best: tuple[int, bool] | None = None
        for allow, pattern in self.rules:
            if _robots_match(pattern, path) or _robots_match(pattern, target):
                length = len(pattern)
                if best is None or length > best[0] or (length == best[0] and allow):
                    best = (length, allow)
        if best is None:
            return True
        return best[1]

    def crawl_delay(self, user_agent: str) -> float | None:
        return self._crawl_delay


def _robots_match(pattern: str, path: str) -> bool:
    """Match a robots path pattern, including * wildcards and $ end anchors."""
    import re

    anchored = pattern.endswith("$")
    raw = pattern[:-1] if anchored else pattern
    regex = "^" + re.escape(raw).replace(r"\*", ".*")
    if anchored:
        regex += "$"
    return re.search(regex, path) is not None


class MappingHttpClient:
    """In-memory client for tests and --offline runs. Keys are exact URLs."""

    def __init__(self, mapping: dict[str, str | bytes], *, default_status: int = 200):
        self.mapping = mapping
        self.default_status = default_status
        self.calls: list[str] = []

    def get(self, url: str, *, accept: str | None = None) -> HttpResponse:
        self.calls.append(url)
        if url not in self.mapping:
            raise HttpError(f"no fixture for {url}")
        body = self.mapping[url]
        if isinstance(body, bytes):
            content = body
            text = body.decode("utf-8", errors="replace")
        else:
            text = body
            content = body.encode("utf-8")
        return HttpResponse(url=url, status_code=self.default_status, text=text, content=content, headers={})
