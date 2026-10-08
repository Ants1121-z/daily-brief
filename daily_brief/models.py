from dataclasses import dataclass
from datetime import datetime

CATEGORIES = ("宏观", "微观", "前沿科技", "研报", "论文")

SHARE_NOTE = {
    "public": "可转发。只发标题和链接，不要粘贴正文。",
    "paper": "可转发。只发标题和链接，不要上传 PDF。",
    "private": "仅自用。来源收费或禁止转载，不要发到群、公众号或朋友圈。",
}


@dataclass(frozen=True)
class Item:
    source_id: str
    source_name: str
    category: str
    title: str
    url: str
    published: datetime | None
    summary: str
    share: str
    title_zh: str = ""
    summary_zh: str = ""

    def note(self) -> str:
        return SHARE_NOTE[self.share]
