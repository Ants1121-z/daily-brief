import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from daily_brief.collect import items_from_hf, items_from_sec, sec_document_url
from daily_brief.deliver import EmailChannel, signed_webhook
from daily_brief.feed import parse_feed, parse_time, plain_text
from daily_brief.models import Item
from daily_brief.render import render_plain
from daily_brief.run import cutoff_for, execute
from daily_brief.select import select_items, urls_to_remember
from daily_brief.translate import translate_items
from daily_brief.state import DigestState

SH = ZoneInfo("Asia/Shanghai")


def item(url, category="宏观", share="public", published=None, source="src"):
    return Item(source, "来源", category, f"标题 {url}", url, published, "摘要", share)


RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item>
  <title>Fed holds rates</title>
  <link>https://example.com/fed</link>
  <description><![CDATA[<p>The committee left the target unchanged.</p>]]></description>
  <pubDate>Thu, 08 Oct 2026 12:00:00 GMT</pubDate>
</item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry>
  <title>A paper</title>
  <link rel="alternate" href="https://arxiv.org/abs/1"/>
  <summary>Abstract text</summary>
  <published>2026-10-08T01:00:00Z</published>
</entry>
</feed>"""


class FeedTests(unittest.TestCase):
    def test_rss_and_atom(self):
        source = {"id": "fed", "name": "美联储", "category": "宏观", "share": "public"}
        rss = parse_feed(RSS, source, 80)
        self.assertEqual(rss[0].url, "https://example.com/fed")
        self.assertIn("unchanged", rss[0].summary)
        self.assertEqual(rss[0].published, datetime(2026, 10, 8, 12, 0, tzinfo=timezone.utc))
        atom = parse_feed(ATOM, source, 80)
        self.assertEqual(atom[0].url, "https://arxiv.org/abs/1")
        self.assertEqual(parse_time("2026-10-08T01:00:00Z").hour, 1)

    def test_plain_text_truncates(self):
        self.assertTrue(plain_text("<b>abcdefghij</b>", 4).endswith("…"))


class SelectTests(unittest.TestCase):
    def test_drops_seen_and_old_and_caps(self):
        now = datetime(2026, 10, 8, 8, tzinfo=SH)
        cutoff = datetime(2026, 10, 8, 0, tzinfo=SH)
        rows = [
            item("old", published=datetime(2026, 10, 7, 0, tzinfo=SH)),
            item("seen", published=now),
            item("a", published=now),
            item("b", published=now),
            item("c", category="论文", share="paper", published=now, source="arxiv"),
        ]
        picked = select_items(rows, {"seen"}, cutoff, per_source=2, per_category=5)
        urls = [row.url for row in picked]
        self.assertEqual(urls, ["a", "b", "c"])

    def test_undated_feed_is_remembered_as_a_batch(self):
        found = [
            item("new", published=None),
            item("old-backlog", published=None),
        ]
        remembered = urls_to_remember(["new"], found)
        self.assertEqual(remembered, ["new", "old-backlog"])


class SecAndShareTests(unittest.TestCase):
    def test_sec_url_and_forms(self):
        payload = json.dumps(
            {
                "filings": {
                    "recent": {
                        "form": ["4", "8-K"],
                        "filingDate": ["2026-10-08", "2026-10-08"],
                        "accessionNumber": ["0001-26-1", "0001-26-2"],
                        "primaryDocument": ["a.xml", "b.htm"],
                    }
                }
            }
        ).encode()
        source = {"id": "sec", "name": "SEC 披露", "category": "微观", "share": "public"}
        found = items_from_sec(payload, "NVIDIA", "0001045810", source, {"8-K"})
        self.assertEqual(len(found), 1)
        self.assertIn("8-K", found[0].title)
        self.assertTrue(found[0].url.endswith("/b.htm"))
        self.assertIn("/1045810/", sec_document_url("0001045810", "0001-26-2", "b.htm"))

    def test_hf_shape(self):
        payload = json.dumps(
            [{"paper": {"id": "123", "title": "Edge model", "summary": "runs locally"}, "publishedAt": "2026-10-08T00:00:00Z"}]
        ).encode()
        source = {"id": "hf", "name": "HF", "category": "前沿科技", "share": "paper"}
        found = items_from_hf(payload, source, 40)
        self.assertEqual(found[0].url, "https://huggingface.co/papers/123")

    def test_render_splits_shareable_and_private(self):
        now = datetime(2026, 10, 8, 8, 20, tzinfo=SH)
        rows = [
            item("https://example.com/a", published=now),
            Item("semi", "SemiAnalysis", "研报", "付费报告", "https://example.com/pay", now, "secret", "private"),
        ]
        text = render_plain("morning", now, now, rows, ["Epoch AI: HTTP 404"])
        self.assertIn("## 可转发", text)
        self.assertIn("## 仅自用", text)
        self.assertIn("不要发到群", text)
        self.assertIn("不要粘贴正文", text)
        self.assertIn("Epoch AI: HTTP 404", text)
        share, private = text.split("## 仅自用", 1)
        self.assertIn("https://example.com/a", share)
        self.assertNotIn("https://example.com/pay", share.split("## 可转发", 1)[1])
        self.assertIn("https://example.com/pay", private)

    def test_bilingual_lines_put_chinese_first(self):
        now = datetime(2026, 10, 8, 8, 20, tzinfo=SH)
        row = Item(
            "fed",
            "美联储",
            "宏观",
            "Fed minutes",
            "https://example.com/fed",
            now,
            "The committee left rates unchanged.",
            "public",
            "美联储会议纪要",
            "委员会维持利率不变。",
        )
        text = render_plain("morning", now, now, [row], [])
        self.assertLess(text.find("美联储会议纪要"), text.find("Fed minutes"))
        self.assertLess(text.find("委员会维持利率不变。"), text.find("The committee left rates unchanged."))
        share = text.split("## 可转发", 1)[1]
        self.assertIn("美联储会议纪要", share)
        self.assertIn("Fed minutes", share)
        self.assertNotIn("委员会维持利率不变。", share)


class TranslateTests(unittest.TestCase):
    def test_uses_cache_and_counts_failures(self):
        calls = []

        def fetch(text: str) -> str:
            calls.append(text)
            if text == "Fed minutes":
                return "美联储会议纪要"
            raise ValueError("down")

        now = datetime(2026, 10, 8, 8, 20, tzinfo=SH)
        rows = [item("https://example.com/a", published=now)]
        rows[0] = Item(
            rows[0].source_id,
            rows[0].source_name,
            rows[0].category,
            "Fed minutes",
            rows[0].url,
            now,
            "broken summary",
            "public",
        )
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "translations.json"
            done, missed = translate_items(rows, cache, fetch=fetch, sleep_fn=lambda _seconds: None)
            again, missed_again = translate_items(done, cache, fetch=fetch, sleep_fn=lambda _seconds: None)
        self.assertEqual(done[0].title_zh, "美联储会议纪要")
        self.assertEqual(done[0].summary_zh, "")
        self.assertEqual(missed, 1)
        self.assertEqual(again[0].title_zh, "美联储会议纪要")
        self.assertEqual(missed_again, 1)
        self.assertEqual(calls.count("Fed minutes"), 1)


class DeliveryTests(unittest.TestCase):
    def test_sign_and_skip_blank_email(self):
        url = signed_webhook("https://oapi.dingtalk.com/robot/send?access_token=abc", "SEC")
        self.assertIn("timestamp=", url)
        self.assertIn("sign=", url)
        self.assertFalse(EmailChannel({}).configured())

    def test_retry_once_then_success(self):
        calls = {"n": 0}

        def flaky(*_args, **_kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("network down")
            return "日报 早报", "正文", "<p>正文</p>", ["https://example.com/a"], []

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sources.json").write_text(
                json.dumps({"sources": [], "lookback_hours": 36, "per_source": 3, "per_category": 5}),
                encoding="utf-8",
            )
            (root / ".env").write_text(
                "SMTP_HOST=h\nSMTP_USER=u\nSMTP_PASSWORD=p\nMAIL_FROM=a@b.c\nMAIL_TO=a@b.c\n",
                encoding="utf-8",
            )
            slept = []
            with (
                mock.patch("daily_brief.run.ROOT", root),
                mock.patch("daily_brief.run.build_digest", side_effect=flaky),
                mock.patch("daily_brief.run.configured_names", return_value=["email"]),
                mock.patch("daily_brief.run.send_channels", return_value={}),
            ):
                code = execute(
                    "morning",
                    retry_seconds=15,
                    sleep_fn=slept.append,
                    now=datetime(2026, 10, 8, 8, 20, tzinfo=SH),
                )
        self.assertEqual(code, 0)
        self.assertEqual(slept, [15])
        self.assertEqual(calls["n"], 2)

    def test_missing_config_does_not_sleep(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sources.json").write_text(json.dumps({"sources": []}), encoding="utf-8")
            slept = []
            with mock.patch("daily_brief.run.ROOT", root):
                with self.assertRaises(Exception):
                    execute("morning", retry_seconds=15, sleep_fn=slept.append, now=datetime(2026, 10, 8, 8, 20, tzinfo=SH))
        self.assertEqual(slept, [])

    def test_cutoff_uses_other_edition(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = DigestState(Path(tmp) / "state.json")
            evening = datetime(2026, 10, 7, 22, 20, tzinfo=SH)
            state.mark([], "evening", evening)
            now = datetime(2026, 10, 8, 8, 20, tzinfo=SH)
            self.assertEqual(cutoff_for("morning", state, now, 36), evening)


if __name__ == "__main__":
    unittest.main()
