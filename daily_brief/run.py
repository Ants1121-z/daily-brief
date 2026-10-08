"""Build one edition and deliver it. One delivery failure retries once."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from daily_brief.collect import DEFAULT_UA, collect_all
from daily_brief.deliver import channels_from_env, send_channels
from daily_brief.render import edition_label, render_html, render_plain
from daily_brief.select import select_items, urls_to_remember
from daily_brief.state import DigestState
from daily_brief.translate import translate_items

ROOT = Path(__file__).resolve().parents[1]
SHANGHAI = ZoneInfo("Asia/Shanghai")
EDITIONS = ("morning", "evening")


class ConfigError(Exception):
    pass


ENV_KEYS = (
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SECURITY",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "MAIL_FROM",
    "MAIL_TO",
    "DINGTALK_WEBHOOK",
    "DINGTALK_SECRET",
    "SEC_USER_AGENT",
)


def load_env(path: Path) -> dict[str, str]:
    env = {key: os.environ[key] for key in ENV_KEYS if os.environ.get(key)}
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            env[key.strip()] = value
    return env


def load_sources(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def cutoff_for(edition: str, state: DigestState, now: datetime, lookback_hours: int) -> datetime:
    other = "evening" if edition == "morning" else "morning"
    stamp = state.last_success.get(other) or state.last_success.get(edition)
    if not stamp:
        return now - timedelta(hours=lookback_hours)
    when = datetime.fromisoformat(stamp)
    if when.tzinfo is None:
        when = when.replace(tzinfo=SHANGHAI)
    return when


def configure_log(log_dir: Path) -> None:
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        handler.close()
        root_logger.removeHandler(handler)
    handler = logging.FileHandler(log_dir / "daily-brief.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)


def shutdown_log() -> None:
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        handler.close()
        root_logger.removeHandler(handler)


def user_agent(env: dict[str, str]) -> str:
    explicit = env.get("SEC_USER_AGENT") or ""
    if explicit:
        return explicit
    contact = env.get("MAIL_FROM") or "local-user@localhost"
    return f"{DEFAULT_UA}; contact: {contact}"


def build_digest(edition: str, now: datetime, env: dict[str, str], state: DigestState, sources_doc: dict):
    cutoff = cutoff_for(edition, state, now, int(sources_doc.get("lookback_hours") or 36))
    found, errors = collect_all(
        sources_doc["sources"],
        timeout=15,
        summary_chars=int(sources_doc.get("summary_chars") or 140),
        user_agent=user_agent(env),
    )
    items = select_items(
        found,
        state.urls(),
        cutoff,
        per_source=int(sources_doc.get("per_source") or 3),
        per_category=int(sources_doc.get("per_category") or 5),
    )
    items, missed = translate_items(items, ROOT / "data" / "translations.json")
    if missed:
        errors.append(f"翻译：{missed} 处没译成中文，已保留英文")
    plain = render_plain(edition, now, cutoff, items, errors)
    subject = f"日报 {edition_label(edition)} {now.astimezone(SHANGHAI).strftime('%Y-%m-%d')}"
    remembered = urls_to_remember([item.url for item in items], found)
    return subject, plain, render_html(plain), remembered, errors


def configured_names(env: dict[str, str]) -> list[str]:
    return [channel.name for channel in channels_from_env(env) if channel.configured()]


def execute(
    edition: str,
    dry_run: bool = False,
    retry_seconds: int = 900,
    sleep_fn=None,
    now: datetime | None = None,
) -> int:
    if edition not in EDITIONS:
        raise ConfigError("edition 只能是 morning 或 evening")
    sleep = sleep_fn or __import__("time").sleep
    now = now or datetime.now(SHANGHAI)
    env = load_env(ROOT / ".env")
    sources_doc = load_sources(ROOT / "sources.json")
    state = DigestState(ROOT / "data" / "state.json")
    log_dir = ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    configure_log(log_dir)

    try:
        return _execute_logged(edition, dry_run, retry_seconds, sleep, now, env, sources_doc, state)
    finally:
        shutdown_log()


def _execute_logged(edition, dry_run, retry_seconds, sleep, now, env, sources_doc, state) -> int:
    if dry_run:
        subject, plain, _html, _urls, _errors = build_digest(edition, now, env, state, sources_doc)
        preview = ROOT / "data" / f"preview-{edition}.md"
        preview.parent.mkdir(parents=True, exist_ok=True)
        preview.write_text(plain, encoding="utf-8")
        print(plain)
        logging.info("dry-run %s subject=%s", edition, subject)
        return 0

    names = configured_names(env)
    if not names:
        logging.error("no channel configured")
        raise ConfigError("邮件和钉钉都还没配置。把 .env.example 复制为 .env 后再运行。")

    def once(pending_channels: list[str] | None):
        subject, plain, html, urls, errors = build_digest(edition, now, env, state, sources_doc)
        if errors and not urls and len(errors) == len(sources_doc["sources"]):
            raise RuntimeError("全部来源都失败了: " + " | ".join(errors[:5]))
        selected = [channel for channel in channels_from_env(env) if pending_channels is None or channel.name in pending_channels]
        failures = send_channels(selected, subject, plain, html)
        return subject, urls, failures

    try:
        subject, urls, failures = once(None)
    except Exception as exc:
        logging.exception("first attempt failed")
        print(f"第一次失败：{exc}。{retry_seconds} 秒后重试一次。")
        sleep(retry_seconds)
        try:
            subject, urls, failures = once(None)
        except Exception as second:
            logging.exception("retry attempt failed")
            print(f"重试仍失败：{second}")
            return 2

    sent_urls = list(urls)
    if failures:
        logging.error("delivery failed %s", failures)
        print(f"推送未完成：{failures}。{retry_seconds} 秒后只重试失败的渠道。")
        sleep(retry_seconds)
        try:
            _subject, urls, failures = once(list(failures))
            sent_urls = list(dict.fromkeys([*sent_urls, *urls]))
        except Exception as exc:
            logging.exception("delivery retry failed")
            print(f"重试仍失败：{exc}")
            if set(failures) != set(names):
                state.mark(sent_urls, edition, now)
            return 2

    if failures:
        logging.error("delivery failed after retry %s", failures)
        print(f"重试后仍有渠道失败：{failures}")
        if set(failures) != set(names):
            state.mark(sent_urls, edition, now)
        return 2

    state.mark(sent_urls, edition, now)
    logging.info("sent %s via %s items=%s", edition, ",".join(names), len(urls))
    print(f"已推送 {subject}，渠道：{', '.join(names)}，条目 {len(urls)}。")
    return 0
