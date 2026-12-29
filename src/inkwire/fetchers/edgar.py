"""SEC EDGAR 8-K fetcher.

Live default: data.sec.gov submissions JSON, filtered to a watchlist.
The classic latest-8-K Atom feed is parsed here too (fixture tests cover it),
but SEC robots.txt disallows /cgi-bin, so Atom mode stays off unless enabled.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree as ET

from inkwire.config import AppConfig, SourceConfig
from inkwire.http import HttpClient, HttpError
from inkwire.models import RawItem
from inkwire.textutil import html_to_text, parse_datetime, strip_html, utcnow

ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
CIK_IN_TITLE = re.compile(r"\((\d{10})\)")
COMPANY_IN_TITLE = re.compile(r"^\S+\s+-\s+(.*?)\s+\(\d{10}\)")


class EdgarFetcher:
    def __init__(self, source: SourceConfig, config: AppConfig):
        self.source = source
        self.config = config
        self.edgar = config.section("edgar")

    def fetch(self, client: HttpClient) -> list[RawItem]:
        mode = str(self.edgar.get("mode", "submissions")).lower()
        if mode == "atom":
            return self._fetch_atom(client)
        return self._fetch_submissions(client)

    def _watchlist(self) -> tuple[set[str], set[str]]:
        watch = self.edgar.get("watchlist") or {}
        tickers = {t.upper() for t in watch.get("tickers") or []}
        ciks = {str(c).zfill(10) for c in watch.get("ciks") or []}
        return tickers, ciks

    def _fetch_atom(self, client: HttpClient) -> list[RawItem]:
        url = self.edgar.get("atom_url")
        response = client.get(url, accept="application/atom+xml, application/xml")
        if response.status_code >= 400:
            raise HttpError(f"EDGAR Atom HTTP {response.status_code}")
        tickers, ciks = self._watchlist()
        cik_to_ticker = {}
        if tickers:
            cik_to_ticker = resolve_tickers(client, self.edgar.get("tickers_url"), tickers)
            ciks |= set(cik_to_ticker)
        items = parse_edgar_atom(response.text, source=self.source)
        if ciks:
            items = [item for item in items if item.extra.get("cik") in ciks]
        for item in items:
            cik = item.extra.get("cik")
            if cik and cik in cik_to_ticker:
                item.extra["ticker"] = cik_to_ticker[cik]
        return items

    def _fetch_submissions(self, client: HttpClient) -> list[RawItem]:
        tickers, ciks = self._watchlist()
        cik_to_meta: dict[str, dict[str, str]] = {cik: {"cik": cik} for cik in ciks}
        if tickers:
            mapping = resolve_tickers(client, self.edgar.get("tickers_url"), tickers)
            for cik, ticker in mapping.items():
                cik_to_meta[cik] = {"cik": cik, "ticker": ticker}
        if not cik_to_meta:
            return []

        forms = {f.upper() for f in self.edgar.get("forms") or ["8-K"]}
        lookback = int(self.edgar.get("lookback_days", 14))
        cutoff = utcnow() - timedelta(days=lookback)
        items: list[RawItem] = []
        template = self.edgar.get(
            "submissions_url", "https://data.sec.gov/submissions/CIK{cik}.json"
        )
        for cik, meta in cik_to_meta.items():
            url = template.format(cik=cik)
            response = client.get(url, accept="application/json")
            if response.status_code >= 400:
                raise HttpError(f"EDGAR submissions HTTP {response.status_code} for {cik}")
            payload = json.loads(response.text)
            items.extend(
                parse_submissions(
                    payload,
                    source=self.source,
                    forms=forms,
                    cutoff=cutoff,
                    ticker=meta.get("ticker", ""),
                )
            )
        items.sort(key=lambda i: i.published_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        max_items = int(self.config.section("fetch").get("max_items_per_source", 20))
        return items[:max_items]


def resolve_tickers(client: HttpClient, tickers_url: str, wanted: set[str]) -> dict[str, str]:
    response = client.get(tickers_url, accept="application/json")
    if response.status_code >= 400:
        raise HttpError(f"SEC company_tickers HTTP {response.status_code}")
    data = json.loads(response.text)
    mapping: dict[str, str] = {}
    for row in data.values():
        ticker = str(row.get("ticker", "")).upper()
        if ticker in wanted:
            mapping[str(row.get("cik_str")).zfill(10)] = ticker
    return mapping


def parse_edgar_atom(xml_text: str, *, source: SourceConfig) -> list[RawItem]:
    root = ET.fromstring(xml_text)
    items: list[RawItem] = []
    entries = root.findall("atom:entry", ATOM_NS) or root.findall("entry")
    for entry in entries:
        title = _atom_text(entry, "title")
        summary_raw = _atom_text(entry, "summary")
        summary = strip_html(summary_raw)
        updated = parse_datetime(_atom_text(entry, "updated"))
        link = ""
        for link_el in list(entry.findall("atom:link", ATOM_NS)) + list(entry.findall("link")):
            href = link_el.attrib.get("href", "")
            if href:
                link = href
                break
        cik_match = CIK_IN_TITLE.search(title or "")
        cik = cik_match.group(1) if cik_match else ""
        company_match = COMPANY_IN_TITLE.search(title or "")
        company = company_match.group(1).strip() if company_match else title
        if not link or not title:
            continue
        items.append(
            RawItem(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                url=link,
                title=title,
                summary=summary,
                content=summary,
                published_at=updated,
                topics=list(source.topics) or ["finance"],
                extra={"cik": cik, "company": company, "form": "8-K"},
            )
        )
    return items


def parse_submissions(
    payload: dict,
    *,
    source: SourceConfig,
    forms: set[str],
    cutoff: datetime,
    ticker: str = "",
) -> list[RawItem]:
    cik = str(payload.get("cik", "")).zfill(10)
    name = payload.get("name") or ticker or cik
    recent = (payload.get("filings") or {}).get("recent") or {}
    forms_list = recent.get("form") or []
    items: list[RawItem] = []
    for i, form in enumerate(forms_list):
        if str(form).upper() not in forms:
            continue
        filing_date = (recent.get("filingDate") or [""])[i]
        published = parse_datetime(filing_date)
        if published and published < cutoff:
            continue
        accession = (recent.get("accessionNumber") or [""])[i]
        primary = (recent.get("primaryDocument") or [""])[i]
        items_filed = ""
        if recent.get("items"):
            items_filed = recent["items"][i] or ""
        cik_int = str(int(cik)) if cik.isdigit() else cik.lstrip("0")
        acc_nodash = accession.replace("-", "")
        if primary:
            url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{primary}"
        else:
            url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{accession}-index.htm"
        ticker_bit = f" ({ticker})" if ticker else ""
        title = f"{form} - {name}{ticker_bit}"
        summary = f"Filed {filing_date}. Accession {accession}."
        if items_filed:
            summary += f" Items: {items_filed}."
        items.append(
            RawItem(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                url=url,
                title=title,
                summary=summary,
                content=summary,
                published_at=published,
                topics=list(source.topics) or ["finance"],
                extra={
                    "cik": cik,
                    "ticker": ticker,
                    "company": name,
                    "form": form,
                    "accession": accession,
                    "items": items_filed,
                },
            )
        )
    return items


def enrich_filing_text(client: HttpClient, item: RawItem, max_chars: int) -> str:
    """Fetch the 8-K document body so number checks have source text to compare."""
    try:
        response = client.get(item.url, accept="text/html, application/xhtml+xml, text/plain")
    except HttpError:
        return item.text_for_grounding
    if response.status_code >= 400:
        return item.text_for_grounding
    text = html_to_text(response.text, max_chars=max_chars)
    return text or item.text_for_grounding


def _atom_text(entry: ET.Element, tag: str) -> str:
    node = entry.find(f"atom:{tag}", ATOM_NS)
    if node is None:
        node = entry.find(tag)
    if node is None or node.text is None:
        return ""
    return node.text.strip()
