"""Fetch configured sources. One dead feed does not blank the digest."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from daily_brief.feed import parse_feed, parse_time, plain_text
from daily_brief.models import Item

DEFAULT_UA = "daily-brief/1.0 (personal research digest)"


class FetchError(Exception):
    pass


def fetch_bytes(url: str, timeout: float, user_agent: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml, */*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise FetchError(f"HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise FetchError(str(exc.reason or exc)) from exc
    except TimeoutError as exc:
        raise FetchError("timeout") from exc


def items_from_hf(payload: bytes, source: dict, summary_chars: int) -> list[Item]:
    try:
        data = json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise FetchError("Hugging Face 返回的不是 JSON") from exc
    rows = data.get("papers") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise FetchError("Hugging Face 论文列表格式变了")
    items: list[Item] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        paper = row.get("paper") if isinstance(row.get("paper"), dict) else row
        title = plain_text(str(paper.get("title") or row.get("title") or ""), 240)
        paper_id = str(paper.get("id") or "").strip()
        url = str(row.get("url") or paper.get("url") or "").strip()
        if not url and paper_id:
            url = f"https://huggingface.co/papers/{paper_id}"
        published = parse_time(str(row.get("publishedAt") or paper.get("publishedAt") or ""))
        summary = plain_text(str(paper.get("summary") or row.get("summary") or ""), summary_chars)
        if not title or not url:
            continue
        items.append(
            Item(
                source_id=source["id"],
                source_name=source["name"],
                category=source["category"],
                title=title,
                url=url,
                published=published,
                summary=summary,
                share=source["share"],
            )
        )
    return items


def sec_document_url(cik: str, accession: str, document: str) -> str:
    acc = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{document}"


def items_from_sec(payload: bytes, company: str, cik: str, source: dict, forms: set[str]) -> list[Item]:
    try:
        data = json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise FetchError(f"{company} 披露 JSON 无法解析") from exc
    recent = ((data.get("filings") or {}).get("recent") or {})
    form_list = recent.get("form") or []
    dates = recent.get("filingDate") or []
    accessions = recent.get("accessionNumber") or []
    documents = recent.get("primaryDocument") or []
    items: list[Item] = []
    for form, day, accession, document in zip(form_list, dates, accessions, documents):
        if form not in forms or not accession or not document:
            continue
        published = None
        if day:
            published = datetime.fromisoformat(f"{day}T23:59:00+08:00").astimezone(timezone.utc)
        url = sec_document_url(cik, accession, document)
        items.append(
            Item(
                source_id=source["id"],
                source_name=source["name"],
                category=source["category"],
                title=f"{company} 提交了 {form}",
                url=url,
                published=published,
                summary=f"文件日期 {day}。",
                share=source["share"],
            )
        )
    return items


def fetch_source(source: dict, timeout: float, summary_chars: int, user_agent: str) -> tuple[list[Item], str | None]:
    kind = source["kind"]
    try:
        if kind == "feed":
            payload = fetch_bytes(source["url"], timeout, user_agent)
            return parse_feed(payload, source, summary_chars), None
        if kind == "hf-papers":
            payload = fetch_bytes(source["url"], timeout, user_agent)
            return items_from_hf(payload, source, summary_chars), None
        if kind == "sec":
            forms = set(source.get("forms") or [])
            items: list[Item] = []
            problems: list[str] = []
            for index, company in enumerate(source.get("companies") or []):
                if index:
                    time.sleep(0.15)
                url = f"https://data.sec.gov/submissions/CIK{company['cik']}.json"
                try:
                    payload = fetch_bytes(url, timeout, user_agent)
                    items.extend(items_from_sec(payload, company["name"], company["cik"], source, forms))
                except FetchError as exc:
                    problems.append(f"{company['name']} {exc}")
            if problems and not items:
                return [], "；".join(problems)
            error = "；".join(problems) if problems else None
            return items, error
    except (FetchError, ValueError) as exc:
        return [], str(exc)
    return [], f"未知来源类型 {kind}"


def collect_all(
    sources: list[dict],
    timeout: float,
    summary_chars: int,
    user_agent: str,
    workers: int = 6,
) -> tuple[list[Item], list[str]]:
    items: list[Item] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(fetch_source, source, timeout, summary_chars, user_agent): source
            for source in sources
        }
        for future in as_completed(futures):
            source = futures[future]
            try:
                found, error = future.result()
            except Exception as exc:  # a source bug should not kill the edition
                found, error = [], str(exc)
            items.extend(found)
            if error:
                errors.append(f"{source['name']}: {error}")
    return items, errors
