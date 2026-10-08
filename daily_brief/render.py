import html
from datetime import datetime

from daily_brief.models import CATEGORIES, Item


EDITION_LABEL = {"morning": "早报", "evening": "晚报"}

FOOTER = (
    "频次：每次都会检查全部来源。没有新发布就写「本时段没有新内容」。"
    "论文和宏观、微观在发布当天出现；Import AI、Epoch、SemiAnalysis、IEEE、Nature、NBER 多数一周才有一条。"
)


def edition_label(edition: str) -> str:
    return EDITION_LABEL[edition]


def format_when(when: datetime | None) -> str:
    if when is None:
        return "日期不详"
    local = when.astimezone()
    return local.strftime("%Y-%m-%d %H:%M")


def _zh_en(chinese: str, english: str) -> list[str]:
    zh = (chinese or "").strip()
    en = (english or "").strip()
    if zh and en and zh != en:
        return [zh, en]
    text = zh or en
    return [text] if text else []


def render_plain(
    edition: str,
    now: datetime,
    cutoff: datetime,
    items: list[Item],
    errors: list[str],
) -> str:
    label = edition_label(edition)
    lines = [
        f"日报 {label} {now.astimezone().strftime('%Y-%m-%d %H:%M')}",
        f"窗口：{cutoff.astimezone().strftime('%Y-%m-%d %H:%M')} 至 {now.astimezone().strftime('%H:%M')}",
        "",
        "下面先是给你自己看的摘要，文末是可转发版本和仅自用清单。标题和摘要都是中文在前、英文在后。",
        "",
    ]
    grouped = {category: [item for item in items if item.category == category] for category in CATEGORIES}
    for category in CATEGORIES:
        lines.append(f"## {category}")
        rows = grouped[category]
        if not rows:
            lines.append("本时段没有新内容。")
            lines.append("")
            continue
        for item in rows:
            title_lines = _zh_en(item.title_zh, item.title)
            lines.append(f"- {title_lines[0]}")
            for extra in title_lines[1:]:
                lines.append(f"  {extra}")
            if item.summary.strip() and item.summary.strip() != item.title.strip():
                for summary_line in _zh_en(item.summary_zh, item.summary):
                    lines.append(f"  {summary_line}")
            lines.append(f"  来源：{item.source_name} · {format_when(item.published)}")
            lines.append(f"  {item.url}")
            lines.append(f"  备注：{item.note()}")
        lines.append("")

    lines.append("## 可转发")
    lines.append("复制这一节即可。只有标题和链接，不含正文摘录。")
    shareable = [item for item in items if item.share in {"public", "paper"}]
    if not shareable:
        lines.append("本时段没有可转发的新内容。")
    else:
        for item in shareable:
            title_lines = _zh_en(item.title_zh, item.title)
            lines.append(f"- 【{item.category}】{title_lines[0]}")
            for extra in title_lines[1:]:
                lines.append(f"  {extra}")
            lines.append(f"  {item.url}")
            lines.append(f"  备注：{item.note()}")
    lines.append("")

    lines.append("## 仅自用")
    private = [item for item in items if item.share == "private"]
    if not private:
        lines.append("本时段没有仅自用的新内容。")
    else:
        for item in private:
            title_lines = _zh_en(item.title_zh, item.title)
            lines.append(f"- 【{item.category}】{title_lines[0]}")
            for extra in title_lines[1:]:
                lines.append(f"  {extra}")
            lines.append(f"  {item.url}")
            lines.append(f"  备注：{item.note()}")
    lines.append("")
    lines.append("翻译是机器翻译，专有名词以英文那一行为准。")
    lines.append(FOOTER)
    if errors:
        lines.append("")
        lines.append("这次没取到的来源：")
        for error in errors:
            lines.append(f"- {error}")
    return "\n".join(lines).strip() + "\n"


def render_html(plain: str) -> str:
    body = html.escape(plain).replace("\n", "<br>\n")
    return (
        "<html><body style=\"font-family:Segoe UI,sans-serif;line-height:1.5\">"
        f"{body}</body></html>"
    )
