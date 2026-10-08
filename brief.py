"""Morning and evening digest. Usage: py -3 brief.py morning|evening [--dry-run]"""

from __future__ import annotations

import argparse
import sys

from daily_brief.run import ConfigError, execute


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="生成并推送早报或晚报")
    parser.add_argument("edition", choices=("morning", "evening"))
    parser.add_argument("--dry-run", action="store_true", help="只生成预览，不推送，不记入已读")
    parser.add_argument("--retry-seconds", type=int, default=900, help="失败后等待的秒数，默认 900")
    args = parser.parse_args(argv)
    try:
        return execute(args.edition, dry_run=args.dry_run, retry_seconds=args.retry_seconds)
    except ConfigError as exc:
        print(exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
