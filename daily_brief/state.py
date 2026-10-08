import json
from datetime import datetime, timedelta
from pathlib import Path


class DigestState:
    def __init__(self, path: Path):
        self.path = path
        self.seen: dict[str, str] = {}
        self.last_success: dict[str, str] = {}
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.seen = dict(raw.get("seen") or {})
            self.last_success = dict(raw.get("last_success") or {})

    def urls(self) -> set[str]:
        return set(self.seen)

    def mark(self, urls: list[str], edition: str, now: datetime) -> None:
        stamp = now.isoformat()
        for url in urls:
            self.seen[url] = stamp
        self.last_success[edition] = stamp
        horizon = now - timedelta(days=45)
        kept: dict[str, str] = {}
        for url, seen_at in self.seen.items():
            try:
                when = datetime.fromisoformat(seen_at)
            except ValueError:
                continue
            if when >= horizon:
                kept[url] = seen_at
        self.seen = kept
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"seen": self.seen, "last_success": self.last_success}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
