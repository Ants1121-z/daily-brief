"""Small RSS and Atom reader. Standard library only."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from daily_brief.models import Item


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def plain_text(value: str, limit: int) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        return text[:limit].rstrip() + "…"
    return text


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = value.strip()
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        parsed = None
    if parsed is not None:
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    iso = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def child_text(node: ElementTree.Element, name: str) -> str:
    for child in list(node):
        if local_name(child.tag) == name and child.text:
            return child.text.strip()
    return ""


def atom_link(node: ElementTree.Element) -> str:
    fallback = ""
    for child in list(node):
        if local_name(child.tag) != "link":
            continue
        href = (child.attrib.get("href") or "").strip()
        if not href:
            continue
        rel = child.attrib.get("rel") or "alternate"
        if rel == "alternate":
            return href
        fallback = fallback or href
    return fallback or child_text(node, "link")


def parse_feed(xml_bytes: bytes, source: dict, summary_chars: int) -> list[Item]:
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise ValueError(f"feed XML 无法解析: {exc}") from exc

    nodes = [node for node in root.iter() if local_name(node.tag) in {"item", "entry"}]
    items: list[Item] = []
    for node in nodes:
        title = plain_text(child_text(node, "title"), 240)
        if local_name(node.tag) == "entry":
            url = atom_link(node)
            summary = child_text(node, "summary") or child_text(node, "content")
            published = parse_time(child_text(node, "published") or child_text(node, "updated"))
        else:
            url = child_text(node, "link") or atom_link(node)
            summary = child_text(node, "description") or child_text(node, "encoded")
            published = parse_time(child_text(node, "pubDate") or child_text(node, "date"))
        url = html.unescape(url).strip()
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
                summary=plain_text(summary, summary_chars),
                share=source["share"],
            )
        )
    return items
