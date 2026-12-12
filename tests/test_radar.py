import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import requests

import main
import publisher


NOW = datetime(2026, 11, 5, 12, tzinfo=timezone.utc)


def item(title, url, category="模型与产品", tier="official", published=None):
    return {
        "id": main.hashlib.sha256(url.encode()).hexdigest()[:20],
        "title": title, "summary": "Original source excerpt", "url": url,
        "source": "test", "tier": tier, "category": category,
        "published_at": (published or NOW - timedelta(hours=2)).isoformat(),
    }


class RadarTests(unittest.TestCase):
    def test_url_validation_and_tracking_removal(self):
        self.assertEqual(main.clean_url("https://Example.com/news/?utm_source=x&id=2#part"),
                         "https://example.com/news?id=2")
        with self.assertRaises(ValueError):
            main.clean_url("javascript:alert(1)")

    def test_feed_collection_uses_dates_and_reports_failures(self):
        stamp = (NOW - timedelta(hours=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
        rss = (f"<rss><channel><item><title>AI model release</title>"
               f"<link>https://example.com/release</link><pubDate>{stamp}</pubDate>"
               f"<description>New &amp; public</description></item></channel></rss>").encode()
        good = SimpleNamespace(content=rss, raise_for_status=lambda: None)
        bad = SimpleNamespace(raise_for_status=lambda: (_ for _ in ()).throw(requests.HTTPError("403")))
        sources = [
            {"name": "good", "url": "https://example.com/feed", "tier": "official", "category": "模型与产品"},
            {"name": "bad", "url": "https://example.com/bad", "tier": "community", "category": "社区实践"},
        ]
        with patch("main.requests.get", side_effect=[good, bad]):
            found, health = main.fetch_raw_news(sources, NOW)
        self.assertEqual(found[0]["summary"], "New & public")
        self.assertEqual([row["ok"] for row in health], [True, False])
        with patch("main.requests.get", return_value=bad):
            with self.assertRaisesRegex(RuntimeError, "all sources failed"):
                main.fetch_raw_news(sources[:1], NOW)

    def test_anthropic_uses_publication_not_modification_time(self):
        source = {"name": "Anthropic", "url": "https://www.anthropic.com/sitemap.xml",
                  "tier": "official", "category": "模型与产品"}
        sitemap = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://www.anthropic.com/research/new</loc><lastmod>2026-11-05T10:00:00Z</lastmod></url>
          <url><loc>https://www.anthropic.com/research/old</loc><lastmod>2026-11-05T09:00:00Z</lastmod></url>
        </urlset>"""
        def page(content):
            return SimpleNamespace(content=content.encode(), text=content, raise_for_status=lambda: None)
        pages = [page(sitemap),
                 page('<title>New AI experiment</title><meta name="description" content="Test method"><meta property="article:published_time" content="2026-11-04T00:00:00Z">'),
                 page('<title>Old AI experiment</title><meta property="article:published_time" content="2026-03-01T00:00:00Z">')]
        with patch("main.requests.get", side_effect=pages):
            found, partial = main.fetch_anthropic_articles(source, NOW)
        self.assertEqual([row["title"] for row in found], ["New AI experiment"])
        self.assertEqual(partial, 0)
        with patch("main.requests.get", side_effect=[pages[0], pages[1], requests.Timeout()]):
            found, partial = main.fetch_anthropic_articles(source, NOW)
        self.assertEqual((len(found), partial), (1, 1))

    def test_selection_deduplicates_filters_age_and_caps_pool(self):
        first = item("AI model launch", "https://example.com/a")
        duplicate = item("AI model launch", "https://example.com/b")
        old = item("AI model old", "https://example.com/old", published=NOW - timedelta(days=4))
        selected = main.select_items([first, duplicate, old], {}, NOW)
        self.assertEqual(len(selected), 1)
        self.assertEqual(main.select_items([first], {first["id"]: NOW.isoformat()}, NOW), [])
        other = item("AI agent tutorial", "https://example.com/c", category="方法与实验")
        self.assertEqual(len(main.select_items([first, other], {}, NOW, limit=1)), 1)

    def test_collect_accumulates_then_digest_sends_once_without_model_key(self):
        current = datetime.now(timezone.utc)
        first = item("AI model launch", "https://example.com/a", published=current - timedelta(hours=23))
        second = item("AI agent tutorial", "https://example.com/b", category="方法与实验",
                      published=current)
        outside_first_day = item("AI model from yesterday", "https://example.com/old",
                                 published=current - timedelta(hours=25))
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            output_path = Path(directory) / "output"
            health = [{"source": "test", "ok": True, "recent": 1}]
            with patch.object(main, "STATE", state_path), patch.object(main, "OUTPUT", output_path), \
                 patch("main.fetch_raw_news", side_effect=[([first, outside_first_day], health), ([second], health)]), \
                 patch.dict(os.environ, {}, clear=True):
                for _ in range(2):
                    with patch.object(sys, "argv", ["main.py", "--collect"]):
                        main.main()
                state = json.loads(state_path.read_text(encoding="utf-8"))
                self.assertEqual(len(state["pending"]), 2)
                with patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": "https://example.com",
                                                  "FEISHU_SECRET": "test"}), \
                     patch("main.send_to_feishu") as send:
                    with patch.object(sys, "argv", ["main.py", "--digest"]):
                        main.main()
                        main.main()
                send.assert_called_once()
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["pending"], [])
            self.assertIn(first["id"], state["processed_ids"])
            self.assertIn(second["id"], state["processed_ids"])

    def test_empty_digest_needs_no_secrets_and_does_not_block_later_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text('{"processed_ids":{},"pending":[]}', encoding="utf-8")
            with patch.object(main, "STATE", path), patch.object(main, "OUTPUT", Path(directory) / "out"), \
                 patch.object(sys, "argv", ["main.py", "--digest"]), \
                 patch.dict(os.environ, {}, clear=True), patch("main.send_to_feishu") as send:
                main.main()
            send.assert_not_called()
            self.assertNotIn("last_digest_day", json.loads(path.read_text(encoding="utf-8")))

    def test_failed_final_collection_keeps_earlier_candidate_and_reports_failure(self):
        current = datetime.now(timezone.utc)
        story = item("AI agent tutorial", "https://example.com/earlier", published=current)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text(json.dumps({"processed_ids": {}, "pending": [story]}), encoding="utf-8")
            with patch.object(main, "STATE", path), patch.object(main, "OUTPUT", Path(directory) / "out"), \
                 patch("main.fetch_raw_news", side_effect=RuntimeError("all sources failed")), \
                 patch.object(sys, "argv", ["main.py", "--collect"]):
                with self.assertRaisesRegex(RuntimeError, "all sources failed"):
                    main.main()
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["pending"]), 1)
            self.assertEqual(saved["health"][0]["error"], "all_failed")
            with patch.object(main, "STATE", path), patch.object(main, "OUTPUT", Path(directory) / "out"), \
                 patch.object(sys, "argv", ["main.py", "--digest"]), \
                 patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": "https://example.com", "FEISHU_SECRET": "test"}), \
                 patch("main.send_to_feishu") as send:
                main.main()
            send.assert_called_once()
            self.assertIn("采集失败", json.dumps(send.call_args.args[0], ensure_ascii=False))

    def test_card_uses_original_text_without_fabricated_reason(self):
        story = item("AI model [launch]", "https://example.com/a")
        card = publisher.build_mobile_card(
            [story], NOW.astimezone(main.EASTERN), NOW.astimezone(main.BEIJING),
            [{"source": "test", "ok": True}],
        )
        content = card["body"]["elements"][2]["content"]
        self.assertIn(r"AI model \[launch\]", content)
        self.assertNotIn("为什么看", content)
        rejected = SimpleNamespace(status_code=200, json=lambda: {"code": 19021})
        with patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": "https://example.com", "FEISHU_SECRET": "test"}):
            with patch("publisher.requests.post", return_value=rejected):
                with self.assertRaisesRegex(RuntimeError, "19021"):
                    publisher.send_to_feishu(card)

    def test_feishu_without_signing_secret_sends_unsigned_card(self):
        accepted = SimpleNamespace(status_code=200, json=lambda: {"code": 0})
        with patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": "https://example.com"}, clear=True), \
             patch("publisher.requests.post", return_value=accepted) as post:
            publisher.send_to_feishu({"schema": "2.0"})
        self.assertEqual(post.call_args.kwargs["json"],
                         {"msg_type": "interactive", "card": {"schema": "2.0"}})


if __name__ == "__main__":
    unittest.main()
