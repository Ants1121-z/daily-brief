from datetime import datetime

from daily_brief.models import CATEGORIES, Item


def select_items(
    items: list[Item],
    seen: set[str],
    cutoff: datetime,
    per_source: int,
    per_category: int,
) -> list[Item]:
    fresh: list[Item] = []
    used: set[str] = set()
    for item in items:
        if not item.url or item.url in seen or item.url in used:
            continue
        if item.published is not None and item.published < cutoff:
            continue
        used.add(item.url)
        fresh.append(item)
    fresh.sort(key=lambda item: item.published or datetime.min.replace(tzinfo=cutoff.tzinfo), reverse=True)

    picked: list[Item] = []
    by_source: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for item in fresh:
        if item.category not in CATEGORIES:
            continue
        if by_source.get(item.source_id, 0) >= per_source:
            continue
        if by_category.get(item.category, 0) >= per_category:
            continue
        picked.append(item)
        by_source[item.source_id] = by_source.get(item.source_id, 0) + 1
        by_category[item.category] = by_category.get(item.category, 0) + 1
    return picked


def urls_to_remember(picked: list[str], found: list[Item]) -> list[str]:
    """Remember every item from a feed that has no dates, so the backlog is not dripped out later."""
    undated_sources = {item.source_id for item in found if item.published is None}
    extra = [item.url for item in found if item.source_id in undated_sources and item.url]
    return list(dict.fromkeys([*picked, *extra]))
